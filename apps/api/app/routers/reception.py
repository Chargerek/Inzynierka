from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.passwords import hash_password
from app.core.security import require_role
from app.db.dependencies import get_db
from app.models import (
    Appointment,
    AppointmentStatus,
    AttendanceStatus,
    PatientProfile,
    Service,
    Sex,
    User,
    UserRole,
)
from app.schemas.booking import (
    AppointmentRead,
    AttendanceUpdateRequest,
    ReceptionAppointmentCreateRequest,
    ReceptionPatientCreateRequest,
    ReceptionPatientRead,
    ReceptionPatientUpdateRequest,
)
from app.services.availability import get_doctor, is_slot_available
from app.services.email import booking_confirmation, send_email

router = APIRouter(
    prefix="/reception",
    tags=["reception"],
    dependencies=[Depends(require_role(UserRole.RECEPTIONIST, UserRole.ADMIN))],
)


@router.get("/patients", response_model=list[ReceptionPatientRead])
def list_patients(db: Session = Depends(get_db)):
    """Lista pacjentów do wyboru przy umawianiu wizyty telefonicznej."""
    statement = (
        select(PatientProfile)
        .join(User, User.id == PatientProfile.user_id)
        .order_by(User.last_name, User.first_name)
    )
    return [
        ReceptionPatientRead(
            id=patient.id,
            first_name=patient.user.first_name,
            last_name=patient.user.last_name,
            email=patient.user.email,
            phone=patient.user.phone,
        )
        for patient in db.scalars(statement)
    ]


@router.post(
    "/patients",
    response_model=ReceptionPatientRead,
    status_code=status.HTTP_201_CREATED,
)
def create_patient(body: ReceptionPatientCreateRequest, db: Session = Depends(get_db)):
    """Recepcja zakłada konto pacjentowi — dane logowania przekazuje mu osobiście."""
    if db.scalar(select(User.id).where(User.email == body.email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Adres e-mail jest już zajęty.",
        )
    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        role=UserRole.PATIENT,
        first_name=body.first_name,
        last_name=body.last_name,
        phone=body.phone,
        sex=Sex(body.sex) if body.sex else None,
        # Konto zakłada recepcja na prośbę pacjenta — odnotowujemy jak przy rejestracji.
        consent_at=datetime.now(timezone.utc),
        must_change_password=body.must_change_password,
    )
    db.add(user)
    db.flush()
    patient = PatientProfile(user_id=user.id)
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return ReceptionPatientRead(
        id=patient.id,
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email,
        phone=user.phone,
    )


@router.post(
    "/appointments",
    response_model=AppointmentRead,
    status_code=status.HTTP_201_CREATED,
)
def create_appointment(
    body: ReceptionAppointmentCreateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Recepcja umawia wizytę: dla pacjenta z bazy albo gościa bez konta."""
    doctor = get_doctor(db, body.doctor_id, for_update=True)
    if doctor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lekarz nie istnieje.",
        )
    service = db.scalar(select(Service).where(Service.id == body.service_id))
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usługa nie istnieje.",
        )

    patient = None
    if body.patient_id is not None:
        patient = db.scalar(
            select(PatientProfile).where(PatientProfile.id == body.patient_id)
        )
        if patient is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Pacjent nie istnieje.",
            )

    start_at = body.start_at
    if start_at.tzinfo is None:
        start_at = start_at.replace(tzinfo=timezone.utc)

    if not is_slot_available(db, doctor, start_at, service.duration_minutes):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Wybrany termin nie jest dostępny.",
        )

    appointment = Appointment(
        patient_id=patient.id if patient is not None else None,
        doctor_id=doctor.id,
        service_id=service.id,
        start_at=start_at,
        end_at=start_at + timedelta(minutes=service.duration_minutes),
        status=AppointmentStatus.CONFIRMED,
        notes=body.notes,
        guest_name=body.guest_name if patient is None else None,
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)

    # Potwierdzenie mailem tylko, gdy wizyta jest powiązana z kontem pacjenta.
    if patient is not None:
        # treść budujemy, póki sesja DB jest otwarta; wysyłka w tle
        subject, body_text = booking_confirmation(appointment)
        background_tasks.add_task(send_email, patient.user.email, subject, body_text)

    return AppointmentRead(
        id=appointment.id,
        start_at=appointment.start_at,
        end_at=appointment.end_at,
        status=appointment.status,
        notes=appointment.notes,
        service=service,
        doctor=None,
        patient=None,
        guest_name=appointment.guest_name,
        attendance=appointment.attendance,
    )


@router.patch("/patients/{patient_id}", response_model=ReceptionPatientRead)
def update_patient(
    patient_id: int,
    body: ReceptionPatientUpdateRequest,
    db: Session = Depends(get_db),
):
    """Poprawka danych pacjenta — literówka w nazwisku, nowy telefon itd."""
    patient = db.scalar(select(PatientProfile).where(PatientProfile.id == patient_id))
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pacjent nie istnieje.",
        )
    user = patient.user
    if body.first_name is not None:
        user.first_name = body.first_name
    if body.last_name is not None:
        user.last_name = body.last_name
    if body.phone is not None:
        user.phone = body.phone
    db.commit()
    return ReceptionPatientRead(
        id=patient.id,
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email,
        phone=user.phone,
    )


@router.patch(
    "/appointments/{appointment_id}/attendance",
    response_model=AppointmentRead,
)
def update_attendance(
    appointment_id: int,
    body: AttendanceUpdateRequest,
    db: Session = Depends(get_db),
):
    """Odhaczenie obecności/nieobecności w planie dnia (null = cofnięcie)."""
    appointment = db.scalar(select(Appointment).where(Appointment.id == appointment_id))
    if appointment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Wizyta nie istnieje.",
        )
    if appointment.status == AppointmentStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nie można odhaczyć obecności dla odwołanej wizyty.",
        )
    appointment.attendance = (
        AttendanceStatus(body.attendance) if body.attendance is not None else None
    )
    db.commit()
    db.refresh(appointment)
    return AppointmentRead(
        id=appointment.id,
        start_at=appointment.start_at,
        end_at=appointment.end_at,
        status=appointment.status,
        notes=appointment.notes,
        service=appointment.service,
        doctor=None,
        patient=None,
        guest_name=appointment.guest_name,
        attendance=appointment.attendance,
    )
