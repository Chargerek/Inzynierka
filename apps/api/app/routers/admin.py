from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.passwords import hash_password
from app.core.security import require_role
from app.db.dependencies import get_db
from app.models import (
    Appointment,
    DoctorProfile,
    MedicalReport,
    PatientProfile,
    Sex,
    User,
    UserRole,
)
from app.schemas.auth import (
    AdminDoctorUpdateRequest,
    AdminPatientRead,
    AdminPatientUpdateRequest,
    AdminUserCreateRequest,
    AdminUserRead,
    AdminUserUpdateRequest,
)
from app.schemas.booking import DoctorRead

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get(
    "/users",
    response_model=list[AdminUserRead],
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def list_users(db: Session = Depends(get_db)):
    return list(db.scalars(select(User).order_by(User.id)))


@router.post(
    "/users",
    response_model=AdminUserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def create_user(body: AdminUserCreateRequest, db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.email == body.email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Adres e-mail jest już zajęty.",
        )
    role = UserRole(body.role)
    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        role=role,
        first_name=body.first_name,
        last_name=body.last_name,
        phone=body.phone,
        sex=Sex(body.sex) if body.sex else None,
        # Konto zakłada administrator — datę zgody odnotowujemy jak przy rejestracji.
        consent_at=datetime.now(timezone.utc),
        must_change_password=body.must_change_password,
    )
    db.add(user)
    db.flush()
    if role == UserRole.PATIENT:
        db.add(PatientProfile(user_id=user.id))
    elif role == UserRole.DERMATOLOGIST:
        db.add(
            DoctorProfile(
                user_id=user.id,
                specialization=body.specialization,
                bio=body.bio,
            )
        )
    db.commit()
    db.refresh(user)
    return user


@router.patch(
    "/users/{user_id}",
    response_model=AdminUserRead,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def update_user(
    user_id: int,
    body: AdminUserUpdateRequest,
    db: Session = Depends(get_db),
):
    """Edycja konta użytkownika (dane, e-mail, opcjonalny reset hasła)."""
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Użytkownik nie istnieje.",
        )
    if body.email is not None and body.email != user.email:
        taken = db.scalar(
            select(User.id).where(User.email == body.email, User.id != user.id)
        )
        if taken is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Adres e-mail jest już zajęty.",
            )
        user.email = body.email
    if body.first_name is not None:
        user.first_name = body.first_name
    if body.last_name is not None:
        user.last_name = body.last_name
    # telefon można też wyczyścić (pusty string -> null)
    if "phone" in body.model_fields_set:
        user.phone = body.phone
    if body.sex is not None:
        user.sex = Sex(body.sex)
    if body.new_password is not None:
        user.password_hash = hash_password(body.new_password)
        # Po resecie przez admina użytkownik ma ustawić własne hasło,
        # chyba że admin wyraźnie odhaczył tę opcję.
        user.must_change_password = (
            body.must_change_password
            if body.must_change_password is not None
            else True
        )
    elif body.must_change_password is not None:
        user.must_change_password = body.must_change_password
    db.commit()
    db.refresh(user)
    return user


@router.patch(
    "/doctors/{doctor_id}",
    response_model=DoctorRead,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def update_doctor(
    doctor_id: int,
    body: AdminDoctorUpdateRequest,
    db: Session = Depends(get_db),
):
    """Edycja profilu lekarza — specjalizacja i bio widoczne przy rezerwacji."""
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.id == doctor_id))
    if doctor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lekarz nie istnieje.",
        )
    if body.specialization is not None:
        doctor.specialization = body.specialization
    # bio można też wyczyścić (pusty string -> null), dlatego patrzymy,
    # czy pole w ogóle przyszło w żądaniu, a nie tylko czy ma wartość.
    if "bio" in body.model_fields_set:
        doctor.bio = body.bio
    db.commit()
    db.refresh(doctor)
    return DoctorRead(
        id=doctor.id,
        user_id=doctor.user_id,
        first_name=doctor.user.first_name,
        last_name=doctor.user.last_name,
        specialization=doctor.specialization,
        bio=doctor.bio,
    )


@router.get(
    "/patients",
    response_model=list[AdminPatientRead],
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def list_patients(db: Session = Depends(get_db)):
    appointments_stats = (
        select(
            Appointment.patient_id,
            func.count(Appointment.id).label("appointments_count"),
        )
        .group_by(Appointment.patient_id)
        .subquery()
    )
    reports_stats = (
        select(
            MedicalReport.patient_id,
            func.count(MedicalReport.id).label("reports_count"),
        )
        .group_by(MedicalReport.patient_id)
        .subquery()
    )
    statement = (
        select(
            PatientProfile,
            appointments_stats.c.appointments_count,
            reports_stats.c.reports_count,
        )
        .join(User, User.id == PatientProfile.user_id)
        .outerjoin(
            appointments_stats,
            appointments_stats.c.patient_id == PatientProfile.id,
        )
        .outerjoin(
            reports_stats,
            reports_stats.c.patient_id == PatientProfile.id,
        )
        .order_by(User.last_name, User.first_name)
    )
    return [
        AdminPatientRead(
            id=patient.id,
            user_id=patient.user_id,
            first_name=patient.user.first_name,
            last_name=patient.user.last_name,
            email=patient.user.email,
            phone=patient.user.phone,
            sex=patient.user.sex.value if patient.user.sex else None,
            birth_date=patient.birth_date,
            created_at=patient.user.created_at,
            appointments_count=appointments_count or 0,
            reports_count=reports_count or 0,
        )
        for patient, appointments_count, reports_count in db.execute(statement)
    ]


@router.patch(
    "/patients/{patient_id}",
    response_model=AdminPatientRead,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def update_patient(
    patient_id: int,
    body: AdminPatientUpdateRequest,
    db: Session = Depends(get_db),
):
    """Edycja danych pacjenta — konto (imię, nazwisko, telefon, płeć) i profil (data urodzenia)."""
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
    if "phone" in body.model_fields_set:
        user.phone = body.phone
    if body.sex is not None:
        user.sex = Sex(body.sex)
    if body.birth_date is not None:
        patient.birth_date = body.birth_date
    db.commit()
    db.refresh(patient)
    appointments_count = db.scalar(
        select(func.count(Appointment.id)).where(Appointment.patient_id == patient.id)
    )
    reports_count = db.scalar(
        select(func.count(MedicalReport.id)).where(MedicalReport.patient_id == patient.id)
    )
    return AdminPatientRead(
        id=patient.id,
        user_id=patient.user_id,
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email,
        phone=user.phone,
        sex=user.sex.value if user.sex else None,
        birth_date=patient.birth_date,
        created_at=user.created_at,
        appointments_count=appointments_count or 0,
        reports_count=reports_count or 0,
    )
