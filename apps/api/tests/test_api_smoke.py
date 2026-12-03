"""Testy dymne API — kluczowe ścieżki HTTP przez TestClient.

Działają na izolowanej bazie testowej (patrz conftest.py), więc nie ruszają
danych demo. Pokrywają: zdrowie API, rejestrację ze zgodą, pełny cykl
rezerwacji (wolny termin → konflikt → odwołanie → ponowna rezerwacja),
kontrolę dostępu (IDOR) oraz limity uploadu zdjęć.
"""

import hashlib
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.passwords import hash_password
from app.models import (
    Appointment,
    AppointmentStatus,
    DoctorProfile,
    PatientProfile,
    Service,
    User,
    UserRole,
    WorkingHours,
)

DEMO_PASSWORD = "Demo123!"

JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64
EXE_BYTES = b"MZ\x90\x00" + b"\x00" * 100


def _next_weekday(start_from: date, weekday: int) -> date:
    delta = (weekday - start_from.weekday()) % 7
    return start_from + timedelta(days=delta or 7)


@pytest.fixture()
def clinic(db_session: Session) -> dict[str, int]:
    doctor_user = User(
        email="dr.test@gabinet.pl",
        password_hash=hash_password(DEMO_PASSWORD),
        role=UserRole.DERMATOLOGIST,
        first_name="Dorota",
        last_name="Testowa",
        consent_at=datetime.now(timezone.utc),
    )
    db_session.add(doctor_user)
    db_session.flush()
    doctor = DoctorProfile(user_id=doctor_user.id, specialization="Dermatologia")
    db_session.add(doctor)
    db_session.flush()
    for weekday in range(7):
        db_session.add(
            WorkingHours(
                doctor_id=doctor.id,
                weekday=weekday,
                start_time=time(8, 0),
                end_time=time(16, 0),
            )
        )
    service = Service(name="Konsultacja testowa", duration_minutes=30, price=100)
    db_session.add(service)
    db_session.commit()
    return {"doctor_id": doctor.id, "service_id": service.id}


def _register_patient(client: TestClient, sex: str = "female") -> tuple[str, str]:
    email = f"pacjent.{uuid4().hex[:8]}@gabinet.pl"
    response = client.post(
        "/auth/register",
        json={
            "email": email,
            "password": DEMO_PASSWORD,
            "first_name": "Test",
            "last_name": "Pacjent",
            "sex": sex,
            "consent_accepted": True,
        },
    )
    assert response.status_code == 201, response.text
    return email, DEMO_PASSWORD


def _login(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict[str, str]:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _patient_profile_id(db_session: Session, email: str) -> int:
    user = db_session.query(User).filter(User.email == email).one()
    return db_session.query(PatientProfile).filter(PatientProfile.user_id == user.id).one().id


def _book(
    client: TestClient,
    headers: dict[str, str],
    clinic_ids: dict[str, int],
    start_at: str,
):
    return client.post(
        "/appointments",
        headers=headers,
        json={
            "doctor_id": clinic_ids["doctor_id"],
            "service_id": clinic_ids["service_id"],
            "start_at": start_at,
        },
    )


def _first_slot(client: TestClient, clinic_ids: dict[str, int], day: date) -> str:
    response = client.get(
        "/availability",
        params={
            "doctor_id": clinic_ids["doctor_id"],
            "service_id": clinic_ids["service_id"],
            "date": day.isoformat(),
        },
    )
    assert response.status_code == 200, response.text
    slots = response.json()["slots"]
    assert slots, "Brak wolnych terminów w klinice testowej"
    return slots[0]["start"]


def test_health_ok(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_anonymous_gets_401(client: TestClient):
    assert client.get("/appointments/me").status_code == 401
    assert client.get("/reports").status_code == 401


def test_register_validation(client: TestClient):
    without_consent = client.post(
        "/auth/register",
        json={
            "email": "bez.zgody@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Bez",
            "last_name": "Zgody",
        },
    )
    assert without_consent.status_code == 422

    consent_false = client.post(
        "/auth/register",
        json={
            "email": "bez.zgody@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Bez",
            "last_name": "Zgody",
            "consent_accepted": False,
        },
    )
    assert consent_false.status_code == 422
    assert "Zgoda" in consent_false.text

    without_sex = client.post(
        "/auth/register",
        json={
            "email": "bez.plci@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Bez",
            "last_name": "Płci",
            "consent_accepted": True,
        },
    )
    assert without_sex.status_code == 422

    bad_sex = client.post(
        "/auth/register",
        json={
            "email": "zla.plec@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Zła",
            "last_name": "Płeć",
            "sex": "inne",
            "consent_accepted": True,
        },
    )
    assert bad_sex.status_code == 422


def test_register_login_me_and_duplicates(client: TestClient):
    email, password = _register_patient(client)

    duplicate = client.post(
        "/auth/register",
        json={
            "email": email,
            "password": password,
            "first_name": "Drugi",
            "last_name": "Konto",
            "sex": "male",
            "consent_accepted": True,
        },
    )
    assert duplicate.status_code == 409

    headers = _login(client, email, password)
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert me.json()["role"] == "patient"
    assert me.json()["sex"] == "female"

    wrong_password = client.post(
        "/auth/login", json={"email": email, "password": "zle-haslo1"}
    )
    assert wrong_password.status_code == 401


def test_booking_conflict_cancel_rebook(client: TestClient, clinic: dict[str, int]):
    email, _ = _register_patient(client)
    headers = _login(client, email)

    day = _next_weekday(date.today() + timedelta(days=1), weekday=1)  # wtorek
    slot = _first_slot(client, clinic, day)

    created = _book(client, headers, clinic, slot)
    assert created.status_code == 201, created.text
    appointment_id = created.json()["id"]
    assert created.json()["status"] == "confirmed"

    conflict = _book(client, headers, clinic, slot)
    assert conflict.status_code == 409

    cancelled = client.post(f"/appointments/{appointment_id}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    rebooked = _book(client, headers, clinic, slot)
    assert rebooked.status_code == 201

    mine = client.get("/appointments/me", headers=headers)
    assert mine.status_code == 200
    assert len(mine.json()) == 2


def test_slot_outside_working_hours_rejected(client: TestClient, clinic: dict[str, int]):
    email, _ = _register_patient(client)
    headers = _login(client, email)

    sunday = _next_weekday(date.today(), weekday=6)
    evening = datetime.combine(sunday, time(20, 0), tzinfo=timezone.utc)
    response = _book(client, headers, clinic, evening.isoformat())
    assert response.status_code == 409


def test_patient_cannot_read_other_patients_findings(
    client: TestClient, db_session: Session
):
    email_a, _ = _register_patient(client)
    email_b, _ = _register_patient(client)
    profile_a = _patient_profile_id(db_session, email_a)

    headers_b = _login(client, email_b)
    forbidden = client.get(f"/patients/{profile_a}/findings", headers=headers_b)
    assert forbidden.status_code == 403

    headers_a = _login(client, email_a)
    own = client.get(f"/patients/{profile_a}/findings", headers=headers_a)
    assert own.status_code == 200


def test_doctor_without_appointment_gets_403(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    email, _ = _register_patient(client)
    profile_id = _patient_profile_id(db_session, email)

    doctor_headers = _login(client, "dr.test@gabinet.pl")
    response = client.get(f"/reports?patient_id={profile_id}", headers=doctor_headers)
    assert response.status_code == 403
    assert "nie jest Twoim pacjentem" in response.text


def test_doctor_patient_list_contains_sex(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    email, _ = _register_patient(client, sex="female")
    profile_id = _patient_profile_id(db_session, email)
    _give_doctor_appointment(db_session, clinic, profile_id)
    doctor_headers = _login(client, "dr.test@gabinet.pl")

    response = client.get("/doctor/patients", headers=doctor_headers)
    assert response.status_code == 200
    entry = next(p for p in response.json() if p["id"] == profile_id)
    assert entry["sex"] == "female"


def _give_doctor_appointment(
    db_session: Session, clinic_ids: dict[str, int], patient_profile_id: int
) -> None:
    start = datetime.now(timezone.utc) + timedelta(days=2)
    db_session.add(
        Appointment(
            patient_id=patient_profile_id,
            doctor_id=clinic_ids["doctor_id"],
            service_id=clinic_ids["service_id"],
            start_at=start,
            end_at=start + timedelta(minutes=30),
            status=AppointmentStatus.CONFIRMED,
        )
    )
    db_session.commit()


def test_upload_limits_and_content_sniffing(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    email, _ = _register_patient(client)
    profile_id = _patient_profile_id(db_session, email)
    _give_doctor_appointment(db_session, clinic, profile_id)
    doctor_headers = _login(client, "dr.test@gabinet.pl")

    report = client.post(
        "/reports",
        headers=doctor_headers,
        json={"patient_id": profile_id, "body_figure": "female", "notes": "test"},
    )
    assert report.status_code == 201, report.text

    finding = client.post(
        "/findings",
        headers=doctor_headers,
        json={
            "report_id": report.json()["id"],
            "side": "front",
            "geometry": {"kind": "marker", "x": 200, "y": 300},
            "color": "czerwony",
            "finding_type": "plama",
        },
    )
    assert finding.status_code == 201, finding.text
    finding_id = finding.json()["id"]

    fake_image = client.post(
        f"/findings/{finding_id}/photos",
        headers=doctor_headers,
        files={"file": ("wirus.jpg", EXE_BYTES, "image/jpeg")},
    )
    assert fake_image.status_code == 415

    too_big = client.post(
        f"/findings/{finding_id}/photos",
        headers=doctor_headers,
        files={"file": ("duze.jpg", JPEG_BYTES + b"\x00" * (6 * 1024 * 1024), "image/jpeg")},
    )
    assert too_big.status_code == 413

    ok = client.post(
        f"/findings/{finding_id}/photos",
        headers=doctor_headers,
        files={"file": ("zmiana.jpg", JPEG_BYTES, "image/jpeg")},
    )
    assert ok.status_code == 201

    # sprzątanie pliku z wolumenu uploadów (rekord i tak zniknie z bazą testową)
    photo_id = ok.json()["id"]
    deleted = client.delete(
        f"/findings/{finding_id}/photos/{photo_id}", headers=doctor_headers
    )
    assert deleted.status_code == 204


def _make_admin(db_session: Session) -> str:
    user = User(
        email="admin.test@gabinet.pl",
        password_hash=hash_password(DEMO_PASSWORD),
        role=UserRole.ADMIN,
        first_name="Adam",
        last_name="Admin",
        consent_at=datetime.now(timezone.utc),
    )
    db_session.add(user)
    db_session.commit()
    return user.email


def test_admin_creates_users(client: TestClient, db_session: Session):
    _make_admin(db_session)
    admin_headers = _login(client, "admin.test@gabinet.pl")

    doctor = client.post(
        "/admin/users",
        headers=admin_headers,
        json={
            "email": "nowy.lekarz@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Nowy",
            "last_name": "Lekarz",
            "role": "dermatologist",
        },
    )
    assert doctor.status_code == 201, doctor.text
    assert doctor.json()["role"] == "dermatologist"
    # nowy lekarz może się zalogować
    _login(client, "nowy.lekarz@gabinet.pl")

    patient = client.post(
        "/admin/users",
        headers=admin_headers,
        json={
            "email": "nowy.pacjent@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Nowa",
            "last_name": "Pacjentka",
            "role": "patient",
            "sex": "female",
        },
    )
    assert patient.status_code == 201, patient.text
    assert patient.json()["role"] == "patient"

    duplicate = client.post(
        "/admin/users",
        headers=admin_headers,
        json={
            "email": "nowy.pacjent@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Drugi",
            "last_name": "Konto",
            "role": "patient",
        },
    )
    assert duplicate.status_code == 409

    # zwykły pacjent i brak logowania nie mają dostępu
    email, _ = _register_patient(client)
    patient_headers = _login(client, email)
    forbidden = client.post(
        "/admin/users",
        headers=patient_headers,
        json={
            "email": "nie.wolno@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Nie",
            "last_name": "Wolno",
            "role": "admin",
        },
    )
    assert forbidden.status_code == 403
    anonymous = client.post(
        "/admin/users",
        json={
            "email": "nie.wolno@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Nie",
            "last_name": "Wolno",
            "role": "admin",
        },
    )
    assert anonymous.status_code == 401


def test_admin_patients_list(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    _make_admin(db_session)
    admin_headers = _login(client, "admin.test@gabinet.pl")
    email, _ = _register_patient(client, sex="female")

    response = client.get("/admin/patients", headers=admin_headers)
    assert response.status_code == 200
    entry = next(p for p in response.json() if p["email"] == email)
    assert entry["first_name"] == "Test"
    assert entry["sex"] == "female"
    assert entry["appointments_count"] == 0
    assert entry["reports_count"] == 0

    # lekarz nie ma dostępu do listy administracyjnej
    doctor_headers = _login(client, "dr.test@gabinet.pl")
    assert client.get("/admin/patients", headers=doctor_headers).status_code == 403


def test_doctor_manages_services(client: TestClient, clinic: dict[str, int]):
    doctor_headers = _login(client, "dr.test@gabinet.pl")

    created = client.post(
        "/services",
        headers=doctor_headers,
        json={"name": "Krioterapia", "duration_minutes": 15, "price": "120.00"},
    )
    assert created.status_code == 201, created.text
    service_id = created.json()["id"]

    updated = client.put(
        f"/services/{service_id}",
        headers=doctor_headers,
        json={"name": "Krioterapia", "duration_minutes": 15, "price": "150.00"},
    )
    assert updated.status_code == 200
    assert updated.json()["price"] == "150.00"

    deleted = client.delete(f"/services/{service_id}", headers=doctor_headers)
    assert deleted.status_code == 204

    # pacjent nie może grzebać w cenniku
    email, _ = _register_patient(client)
    patient_headers = _login(client, email)
    forbidden = client.post(
        "/services",
        headers=patient_headers,
        json={"name": "Nielegalna", "duration_minutes": 10, "price": "1.00"},
    )
    assert forbidden.status_code == 403


def _make_receptionist(db_session: Session) -> str:
    user = User(
        email="recepcja.test@gabinet.pl",
        password_hash=hash_password(DEMO_PASSWORD),
        role=UserRole.RECEPTIONIST,
        first_name="Renata",
        last_name="Recepcja",
        consent_at=datetime.now(timezone.utc),
    )
    db_session.add(user)
    db_session.commit()
    return user.email


def test_receptionist_views_day_schedule(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    _make_receptionist(db_session)
    reception_headers = _login(client, "recepcja.test@gabinet.pl")

    email, _ = _register_patient(client)
    patient_headers = _login(client, email)
    day = _next_weekday(date.today() + timedelta(days=1), weekday=2)  # środa
    slot = _first_slot(client, clinic, day)
    booked = _book(client, patient_headers, clinic, slot)
    assert booked.status_code == 201, booked.text

    params = {
        "from": f"{day.isoformat()}T00:00:00+00:00",
        "to": f"{(day + timedelta(days=1)).isoformat()}T00:00:00+00:00",
    }
    schedule = client.get("/doctor/appointments", headers=reception_headers, params=params)
    assert schedule.status_code == 200, schedule.text
    items = schedule.json()
    assert len(items) == 1
    # recepcja widzi także lekarza i pacjenta wizyty
    assert items[0]["doctor"]["first_name"] == "Dorota"
    assert items[0]["patient"]["first_name"] == "Test"
    assert items[0]["service"]["name"] == "Konsultacja testowa"

    # pacjent i anon nie mają dostępu do kalendarza gabinetu
    forbidden = client.get("/doctor/appointments", headers=patient_headers, params=params)
    assert forbidden.status_code == 403
    anonymous = client.get("/doctor/appointments", params=params)
    assert anonymous.status_code == 401


def test_receptionist_cancels_appointment_and_runs_reminders(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    _make_receptionist(db_session)
    reception_headers = _login(client, "recepcja.test@gabinet.pl")

    email, _ = _register_patient(client)
    patient_headers = _login(client, email)
    day = _next_weekday(date.today() + timedelta(days=1), weekday=3)  # czwartek
    slot = _first_slot(client, clinic, day)
    booked = _book(client, patient_headers, clinic, slot)
    assert booked.status_code == 201, booked.text
    appointment_id = booked.json()["id"]

    # recepcja odwołuje wizytę pacjenta (pacjent sam może tylko przed startem wizyty)
    cancelled = client.post(
        f"/appointments/{appointment_id}/cancel", headers=reception_headers
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["patient"]["first_name"] == "Test"

    # drugi raz już nie wolno
    again = client.post(
        f"/appointments/{appointment_id}/cancel", headers=reception_headers
    )
    assert again.status_code == 409

    # recepcja może wysłać przypomnienia e-mail
    reminders = client.post("/appointments/run-reminders", headers=reception_headers)
    assert reminders.status_code == 200, reminders.text
    assert "candidates" in reminders.json()
    assert "sent" in reminders.json()

    # pacjent nie może uruchamiać przypomnień
    forbidden = client.post("/appointments/run-reminders", headers=patient_headers)
    assert forbidden.status_code == 403


def test_reception_books_for_patient_and_guest(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    _make_receptionist(db_session)
    reception_headers = _login(client, "recepcja.test@gabinet.pl")

    # lista pacjentów do wyboru
    email, _ = _register_patient(client)
    patient_headers = _login(client, email)
    patient_id = _patient_profile_id(db_session, email)

    patients = client.get("/reception/patients", headers=reception_headers)
    assert patients.status_code == 200, patients.text
    assert any(item["id"] == patient_id for item in patients.json())

    # recepcja zakłada konto pacjentowi (dane logowania przekaże mu osobiście)
    created_patient = client.post(
        "/reception/patients",
        headers=reception_headers,
        json={
            "email": "senior@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Stanisław",
            "last_name": "Kowal",
            "phone": "600700800",
        },
    )
    assert created_patient.status_code == 201, created_patient.text
    senior_id = created_patient.json()["id"]
    # konto działa od razu — senior może się zalogować po podaniu danych
    _login(client, "senior@gabinet.pl")
    duplicate = client.post(
        "/reception/patients",
        headers=reception_headers,
        json={
            "email": "senior@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Stanisław",
            "last_name": "Kowal",
        },
    )
    assert duplicate.status_code == 409

    # wizyta dla pacjenta z bazy — pacjent widzi ją u siebie
    day = _next_weekday(date.today() + timedelta(days=1), weekday=4)  # piątek
    slot = _first_slot(client, clinic, day)
    booked = client.post(
        "/reception/appointments",
        headers=reception_headers,
        json={
            "doctor_id": clinic["doctor_id"],
            "service_id": clinic["service_id"],
            "start_at": slot,
            "patient_id": senior_id,
            "notes": "Umówiona telefonicznie przez recepcję.",
        },
    )
    assert booked.status_code == 201, booked.text
    senior_headers = _login(client, "senior@gabinet.pl")
    # konto od recepcji ma wymuszoną zmianę hasła — API blokuje resztę endpointów
    blocked = client.get("/appointments/me", headers=senior_headers)
    assert blocked.status_code == 403
    changed = client.post(
        "/auth/change-password",
        headers=senior_headers,
        json={"current_password": DEMO_PASSWORD, "new_password": "Senior123"},
    )
    assert changed.status_code == 200, changed.text
    mine = client.get("/appointments/me", headers=senior_headers)
    assert any(item["notes"] == "Umówiona telefonicznie przez recepcję." for item in mine.json())

    # wizyta gościa bez konta — tylko imię i nazwisko
    guest_slot_response = client.get(
        "/availability",
        params={
            "doctor_id": clinic["doctor_id"],
            "service_id": clinic["service_id"],
            "date": day.isoformat(),
        },
    )
    guest_slot = guest_slot_response.json()["slots"][0]["start"]
    guest = client.post(
        "/reception/appointments",
        headers=reception_headers,
        json={
            "doctor_id": clinic["doctor_id"],
            "service_id": clinic["service_id"],
            "start_at": guest_slot,
            "guest_name": "Genowefa Brzęczyszczykiewicz",
        },
    )
    assert guest.status_code == 201, guest.text
    assert guest.json()["guest_name"] == "Genowefa Brzęczyszczykiewicz"
    assert guest.json()["patient"] is None

    # wizyta gościa widoczna w planie dnia recepcji z nazwiskiem
    params = {
        "from": f"{day.isoformat()}T00:00:00+00:00",
        "to": f"{(day + timedelta(days=1)).isoformat()}T00:00:00+00:00",
    }
    schedule = client.get("/doctor/appointments", headers=reception_headers, params=params)
    guest_item = next(
        item for item in schedule.json() if item["id"] == guest.json()["id"]
    )
    assert guest_item["guest_name"] == "Genowefa Brzęczyszczykiewicz"
    assert guest_item["patient"] is None

    # odwołanie wizyty gościa działa (bez wysyłki e-maila)
    cancelled = client.post(
        f"/appointments/{guest.json()['id']}/cancel", headers=reception_headers
    )
    assert cancelled.status_code == 200, cancelled.text

    # bez pacjenta i bez nazwiska gościa — błąd walidacji
    missing = client.post(
        "/reception/appointments",
        headers=reception_headers,
        json={
            "doctor_id": clinic["doctor_id"],
            "service_id": clinic["service_id"],
            "start_at": guest_slot,
        },
    )
    assert missing.status_code == 422

    # pacjent nie ma dostępu do endpointów recepcji
    forbidden = client.get("/reception/patients", headers=patient_headers)
    assert forbidden.status_code == 403


def test_admin_creates_receptionist_without_extra_powers(
    client: TestClient, db_session: Session
):
    _make_admin(db_session)
    admin_headers = _login(client, "admin.test@gabinet.pl")

    created = client.post(
        "/admin/users",
        headers=admin_headers,
        json={
            "email": "nowa.recepcja@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Nowa",
            "last_name": "Recepcja",
            "role": "receptionist",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "receptionist"

    reception_headers = _login(client, "nowa.recepcja@gabinet.pl")
    # recepcja nie zarządza użytkownikami
    users = client.get("/admin/users", headers=reception_headers)
    assert users.status_code == 403
    # ani cennikiem
    service = client.post(
        "/services",
        headers=reception_headers,
        json={"name": "Nielegalna", "duration_minutes": 10, "price": "1.00"},
    )
    assert service.status_code == 403


# ---------------------- Hasła: zmiana i reset -----------------------


def test_change_password_flow(client: TestClient):
    email, _ = _register_patient(client)
    headers = _login(client, email)

    wrong_current = client.post(
        "/auth/change-password",
        headers=headers,
        json={"current_password": "zleHaslo1", "new_password": "NoweHaslo1"},
    )
    assert wrong_current.status_code == 400

    weak = client.post(
        "/auth/change-password",
        headers=headers,
        json={"current_password": DEMO_PASSWORD, "new_password": "krotkie"},
    )
    assert weak.status_code == 422

    changed = client.post(
        "/auth/change-password",
        headers=headers,
        json={"current_password": DEMO_PASSWORD, "new_password": "NoweHaslo1"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["must_change_password"] is False

    old_login = client.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert old_login.status_code == 401
    _login(client, email, "NoweHaslo1")


def test_reception_patient_forced_password_change(
    client: TestClient, db_session: Session
):
    _make_receptionist(db_session)
    reception_headers = _login(client, "recepcja.test@gabinet.pl")

    # domyślnie recepcja wymusza zmianę hasła przy pierwszym logowaniu
    created = client.post(
        "/reception/patients",
        headers=reception_headers,
        json={
            "email": "zmiana@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Zofia",
            "last_name": "Zmienna",
        },
    )
    assert created.status_code == 201, created.text

    patient_headers = _login(client, "zmiana@gabinet.pl")
    me = client.get("/auth/me", headers=patient_headers)
    assert me.json()["must_change_password"] is True

    changed = client.post(
        "/auth/change-password",
        headers=patient_headers,
        json={"current_password": DEMO_PASSWORD, "new_password": "Wlasne123"},
    )
    assert changed.status_code == 200, changed.text
    me_after = client.get("/auth/me", headers=patient_headers)
    assert me_after.json()["must_change_password"] is False

    # z odznaczonym checkboxem — bez wymuszenia
    created_relaxed = client.post(
        "/reception/patients",
        headers=reception_headers,
        json={
            "email": "spokojna@gabinet.pl",
            "password": DEMO_PASSWORD,
            "first_name": "Spokojna",
            "last_name": "Pacjentka",
            "must_change_password": False,
        },
    )
    assert created_relaxed.status_code == 201, created_relaxed.text
    me_relaxed = client.get(
        "/auth/me", headers=_login(client, "spokojna@gabinet.pl")
    )
    assert me_relaxed.json()["must_change_password"] is False


def test_password_reset_via_email_token(client: TestClient, db_session: Session):
    email, _ = _register_patient(client)

    response = client.post("/auth/forgot-password", json={"email": email})
    assert response.status_code == 200, response.text
    # odpowiedź nie zdradza, czy konto istnieje
    unknown = client.post(
        "/auth/forgot-password", json={"email": "nieznany@gabinet.pl"}
    )
    assert unknown.status_code == 200

    user = db_session.query(User).filter(User.email == email).one()
    assert user.password_reset_token_hash is not None
    assert user.password_reset_expires_at is not None

    # symulujemy kliknięcie linku z maila — znamy token, bo sami go ustawiamy
    token = "testowy-token-resetu"
    user.password_reset_token_hash = hashlib.sha256(token.encode()).hexdigest()
    db_session.commit()

    wrong_token = client.post(
        "/auth/reset-password",
        json={"token": "inny-token", "new_password": "NoweHaslo1"},
    )
    assert wrong_token.status_code == 400

    ok = client.post(
        "/auth/reset-password",
        json={"token": token, "new_password": "NoweHaslo1"},
    )
    assert ok.status_code == 200, ok.text
    db_session.refresh(user)
    assert user.password_reset_token_hash is None
    assert user.must_change_password is False
    _login(client, email, "NoweHaslo1")

    # wygasły token nie działa
    user.password_reset_token_hash = hashlib.sha256(b"stary").hexdigest()
    user.password_reset_expires_at = datetime.now(timezone.utc) - timedelta(hours=2)
    db_session.commit()
    expired = client.post(
        "/auth/reset-password",
        json={"token": "stary", "new_password": "InneHaslo1"},
    )
    assert expired.status_code == 400


# ----------------------- Obecność w planie dnia ----------------------


def test_reception_marks_attendance(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    _make_receptionist(db_session)
    reception_headers = _login(client, "recepcja.test@gabinet.pl")
    email, _ = _register_patient(client)
    patient_headers = _login(client, email)

    day = _next_weekday(date.today() + timedelta(days=1), weekday=4)  # piątek
    slot = _first_slot(client, clinic, day)
    booked = _book(client, patient_headers, clinic, slot)
    assert booked.status_code == 201, booked.text
    appointment_id = booked.json()["id"]

    marked = client.patch(
        f"/reception/appointments/{appointment_id}/attendance",
        headers=reception_headers,
        json={"attendance": "present"},
    )
    assert marked.status_code == 200, marked.text
    assert marked.json()["attendance"] == "present"

    # obecność widać w planie dnia
    schedule = client.get(
        "/doctor/appointments",
        headers=reception_headers,
        params={
            "from": f"{day.isoformat()}T00:00:00+00:00",
            "to": f"{(day + timedelta(days=1)).isoformat()}T00:00:00+00:00",
        },
    )
    item = next(i for i in schedule.json() if i["id"] == appointment_id)
    assert item["attendance"] == "present"

    absent = client.patch(
        f"/reception/appointments/{appointment_id}/attendance",
        headers=reception_headers,
        json={"attendance": "absent"},
    )
    assert absent.json()["attendance"] == "absent"

    cleared = client.patch(
        f"/reception/appointments/{appointment_id}/attendance",
        headers=reception_headers,
        json={"attendance": None},
    )
    assert cleared.json()["attendance"] is None

    # pacjent nie może odhaczać obecności
    forbidden = client.patch(
        f"/reception/appointments/{appointment_id}/attendance",
        headers=patient_headers,
        json={"attendance": "present"},
    )
    assert forbidden.status_code == 403

    # odwołanej wizyty nie da się odhaczyć
    cancel = client.post(
        f"/appointments/{appointment_id}/cancel", headers=patient_headers
    )
    assert cancel.status_code == 200, cancel.text
    conflict = client.patch(
        f"/reception/appointments/{appointment_id}/attendance",
        headers=reception_headers,
        json={"attendance": "present"},
    )
    assert conflict.status_code == 409


# --------------------------- Urlopy lekarza ---------------------------


def test_doctor_time_off_blocks_booking(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    doctor_headers = _login(client, "dr.test@gabinet.pl")
    email, _ = _register_patient(client)
    patient_headers = _login(client, email)

    day = _next_weekday(date.today() + timedelta(days=1), weekday=4)  # piątek
    assert _first_slot(client, clinic, day)  # przed urlopem są wolne terminy

    created = client.post(
        f"/doctors/{clinic['doctor_id']}/time-off",
        headers=doctor_headers,
        json={
            "start_date": day.isoformat(),
            "end_date": day.isoformat(),
            "reason": "Urlop",
        },
    )
    assert created.status_code == 201, created.text
    entry_id = created.json()["id"]

    # w dzień urlopu nie ma wolnych terminów
    slots = client.get(
        "/availability",
        params={
            "doctor_id": clinic["doctor_id"],
            "service_id": clinic["service_id"],
            "date": day.isoformat(),
        },
    )
    assert slots.status_code == 200
    assert slots.json()["slots"] == []

    # rezerwacja na ten dzień jest odrzucana także bezpośrednio przez API
    booked = _book(client, patient_headers, clinic, f"{day.isoformat()}T10:00:00+00:00")
    assert booked.status_code == 409

    # kolejny piątek poza urlopem działa normalnie
    other_day = day + timedelta(days=7)
    assert _first_slot(client, clinic, other_day)

    # pacjent nie zarządza urlopami lekarza
    forbidden = client.post(
        f"/doctors/{clinic['doctor_id']}/time-off",
        headers=patient_headers,
        json={"start_date": other_day.isoformat(), "end_date": other_day.isoformat()},
    )
    assert forbidden.status_code == 403

    # błędny zakres dat — walidacja
    invalid = client.post(
        f"/doctors/{clinic['doctor_id']}/time-off",
        headers=doctor_headers,
        json={
            "start_date": day.isoformat(),
            "end_date": (day - timedelta(days=1)).isoformat(),
        },
    )
    assert invalid.status_code == 422

    # koniec urlopu — termin wraca
    deleted = client.delete(
        f"/doctors/{clinic['doctor_id']}/time-off/{entry_id}",
        headers=doctor_headers,
    )
    assert deleted.status_code == 204
    assert _first_slot(client, clinic, day)


# -------------------- Recepcja: edycja i admin --------------------


def test_reception_updates_patient_data(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    _make_receptionist(db_session)
    reception_headers = _login(client, "recepcja.test@gabinet.pl")
    email, _ = _register_patient(client)
    patient_headers = _login(client, email)
    patient_id = _patient_profile_id(db_session, email)

    updated = client.patch(
        f"/reception/patients/{patient_id}",
        headers=reception_headers,
        json={"last_name": "Kowalczyk", "phone": "600 700 800"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["last_name"] == "Kowalczyk"
    assert updated.json()["phone"] == "600 700 800"
    assert updated.json()["first_name"] == "Test"

    invalid_phone = client.patch(
        f"/reception/patients/{patient_id}",
        headers=reception_headers,
        json={"phone": "abc"},
    )
    assert invalid_phone.status_code == 422

    forbidden = client.patch(
        f"/reception/patients/{patient_id}",
        headers=patient_headers,
        json={"first_name": "Inne"},
    )
    assert forbidden.status_code == 403


def test_admin_can_book_via_reception_endpoints(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    _make_admin(db_session)
    admin_headers = _login(client, "admin.test@gabinet.pl")
    email, _ = _register_patient(client)
    patient_id = _patient_profile_id(db_session, email)

    day = _next_weekday(date.today() + timedelta(days=1), weekday=4)  # piątek
    slot = _first_slot(client, clinic, day)
    booked = client.post(
        "/reception/appointments",
        headers=admin_headers,
        json={
            "doctor_id": clinic["doctor_id"],
            "service_id": clinic["service_id"],
            "start_at": slot,
            "patient_id": patient_id,
        },
    )
    assert booked.status_code == 201, booked.text

    # admin też widzi listę pacjentów i odhacza obecność
    patients = client.get("/reception/patients", headers=admin_headers)
    assert patients.status_code == 200
    attendance = client.patch(
        f"/reception/appointments/{booked.json()['id']}/attendance",
        headers=admin_headers,
        json={"attendance": "present"},
    )
    assert attendance.status_code == 200


def test_admin_updates_user_account(client: TestClient, db_session: Session):
    _make_admin(db_session)
    admin_headers = _login(client, "admin.test@gabinet.pl")
    email, _ = _register_patient(client)
    user_id = db_session.query(User).filter(User.email == email).one().id

    updated = client.patch(
        f"/admin/users/{user_id}",
        headers=admin_headers,
        json={"first_name": "Zygmunt", "phone": "600 700 800"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["first_name"] == "Zygmunt"
    assert updated.json()["phone"] == "600 700 800"
    assert updated.json()["last_name"] == "Pacjent"

    # zajęty e-mail -> 409
    conflict = client.patch(
        f"/admin/users/{user_id}",
        headers=admin_headers,
        json={"email": "admin.test@gabinet.pl"},
    )
    assert conflict.status_code == 409

    # wolny e-mail -> logowanie nowym adresem działa
    renamed = client.patch(
        f"/admin/users/{user_id}",
        headers=admin_headers,
        json={"email": "zygmunt.nowy@gabinet.pl"},
    )
    assert renamed.status_code == 200, renamed.text
    _login(client, "zygmunt.nowy@gabinet.pl")

    # reset hasła -> stare przestaje działać, nowe wymusza ustawienie własnego
    reset = client.patch(
        f"/admin/users/{user_id}",
        headers=admin_headers,
        json={"new_password": "NoweHaslo123"},
    )
    assert reset.status_code == 200, reset.text
    old_login = client.post(
        "/auth/login",
        json={"email": "zygmunt.nowy@gabinet.pl", "password": DEMO_PASSWORD},
    )
    assert old_login.status_code == 401
    fresh_login = client.post(
        "/auth/login",
        json={"email": "zygmunt.nowy@gabinet.pl", "password": "NoweHaslo123"},
    )
    assert fresh_login.status_code == 200
    fresh_headers = {"Authorization": f"Bearer {fresh_login.json()['access_token']}"}
    me = client.get("/auth/me", headers=fresh_headers)
    assert me.json()["must_change_password"] is True

    # zwykły pacjent nie może edytować kont
    forbidden = client.patch(
        f"/admin/users/{user_id}",
        headers=fresh_headers,
        json={"first_name": "Haker"},
    )
    assert forbidden.status_code == 403


def test_admin_updates_doctor_profile(
    client: TestClient, db_session: Session, clinic: dict[str, int]
):
    _make_admin(db_session)
    admin_headers = _login(client, "admin.test@gabinet.pl")

    updated = client.patch(
        f"/admin/doctors/{clinic['doctor_id']}",
        headers=admin_headers,
        json={
            "specialization": "Dermatologia estetyczna",
            "bio": "  10 lat doświadczenia.  ",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["specialization"] == "Dermatologia estetyczna"
    assert updated.json()["bio"] == "10 lat doświadczenia."

    # wyczyszczenie bio pustym stringiem
    cleared = client.patch(
        f"/admin/doctors/{clinic['doctor_id']}",
        headers=admin_headers,
        json={"bio": ""},
    )
    assert cleared.status_code == 200
    assert cleared.json()["bio"] is None

    listed = client.get("/doctors")
    entry = next(d for d in listed.json() if d["id"] == clinic["doctor_id"])
    assert entry["specialization"] == "Dermatologia estetyczna"

    missing = client.patch(
        "/admin/doctors/9999", headers=admin_headers, json={"bio": "x"}
    )
    assert missing.status_code == 404


def test_admin_updates_patient(client: TestClient, db_session: Session):
    _make_admin(db_session)
    admin_headers = _login(client, "admin.test@gabinet.pl")
    email, _ = _register_patient(client)
    patient_id = _patient_profile_id(db_session, email)

    updated = client.patch(
        f"/admin/patients/{patient_id}",
        headers=admin_headers,
        json={"last_name": "Nowaczek", "birth_date": "1990-05-15"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["last_name"] == "Nowaczek"
    assert updated.json()["birth_date"] == "1990-05-15"
    assert updated.json()["first_name"] == "Test"

    listed = client.get("/admin/patients", headers=admin_headers)
    entry = next(p for p in listed.json() if p["id"] == patient_id)
    assert entry["last_name"] == "Nowaczek"
    assert entry["birth_date"] == "1990-05-15"

    invalid_phone = client.patch(
        f"/admin/patients/{patient_id}",
        headers=admin_headers,
        json={"phone": "abc"},
    )
    assert invalid_phone.status_code == 422

    missing = client.patch(
        "/admin/patients/9999", headers=admin_headers, json={"first_name": "X"}
    )
    assert missing.status_code == 404
