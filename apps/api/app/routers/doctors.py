from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.dependencies import get_db
from app.models import DoctorProfile, DoctorTimeOff, User, UserRole, WorkingHours
from app.schemas.booking import (
    DoctorRead,
    TimeOffCreateRequest,
    TimeOffRead,
    WorkingHoursRead,
    WorkingHoursReplaceRequest,
)

router = APIRouter(prefix="/doctors", tags=["doctors"])


def _to_read(doctor: DoctorProfile) -> DoctorRead:
    return DoctorRead(
        id=doctor.id,
        user_id=doctor.user_id,
        first_name=doctor.user.first_name,
        last_name=doctor.user.last_name,
        specialization=doctor.specialization,
        bio=doctor.bio,
    )


@router.get("", response_model=list[DoctorRead])
def list_doctors(db: Session = Depends(get_db)):
    doctors = list(db.scalars(select(DoctorProfile).order_by(DoctorProfile.id)))
    return [_to_read(doctor) for doctor in doctors]


@router.get("/{doctor_id}/working-hours", response_model=list[WorkingHoursRead])
def get_working_hours(doctor_id: int, db: Session = Depends(get_db)):
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.id == doctor_id))
    if doctor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lekarz nie istnieje.",
        )
    return list(
        db.scalars(
            select(WorkingHours)
            .where(WorkingHours.doctor_id == doctor_id)
            .order_by(WorkingHours.weekday, WorkingHours.start_time)
        )
    )


def _can_manage_doctor(db: Session, user: User, doctor_id: int, what: str) -> None:
    """Lekarz zarządza tylko własnym profilem, admin wszystkimi."""
    if user.role == UserRole.DERMATOLOGIST:
        own_profile = db.scalar(
            select(DoctorProfile).where(DoctorProfile.user_id == user.id)
        )
        if own_profile is None or own_profile.id != doctor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Możesz zarządzać tylko własnymi {what}.",
            )
    elif user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brak uprawnień.",
        )


@router.put(
    "/{doctor_id}/working-hours",
    response_model=list[WorkingHoursRead],
)
def replace_working_hours(
    doctor_id: int,
    body: WorkingHoursReplaceRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _can_manage_doctor(db, user, doctor_id, "godzinami pracy")
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.id == doctor_id))
    if doctor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lekarz nie istnieje.",
        )
    for existing in db.scalars(
        select(WorkingHours).where(WorkingHours.doctor_id == doctor_id)
    ):
        db.delete(existing)
    for entry in body.entries:
        db.add(
            WorkingHours(
                doctor_id=doctor_id,
                weekday=entry.weekday,
                start_time=entry.start_time,
                end_time=entry.end_time,
            )
        )
    db.commit()
    return list(
        db.scalars(
            select(WorkingHours)
            .where(WorkingHours.doctor_id == doctor_id)
            .order_by(WorkingHours.weekday, WorkingHours.start_time)
        )
    )


# ------------------------- Urlopy / nieobecności --------------------------


@router.get("/{doctor_id}/time-off", response_model=list[TimeOffRead])
def list_time_off(doctor_id: int, db: Session = Depends(get_db)):
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.id == doctor_id))
    if doctor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lekarz nie istnieje.",
        )
    return list(
        db.scalars(
            select(DoctorTimeOff)
            .where(DoctorTimeOff.doctor_id == doctor_id)
            .order_by(DoctorTimeOff.start_date)
        )
    )


@router.post(
    "/{doctor_id}/time-off",
    response_model=TimeOffRead,
    status_code=status.HTTP_201_CREATED,
)
def create_time_off(
    doctor_id: int,
    body: TimeOffCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Urlop lekarza — w tych dniach system nie pokazuje wolnych terminów."""
    _can_manage_doctor(db, user, doctor_id, "urlopami")
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.id == doctor_id))
    if doctor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lekarz nie istnieje.",
        )
    entry = DoctorTimeOff(
        doctor_id=doctor_id,
        start_date=body.start_date,
        end_date=body.end_date,
        reason=body.reason,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/{doctor_id}/time-off/{time_off_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_time_off(
    doctor_id: int,
    time_off_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _can_manage_doctor(db, user, doctor_id, "urlopami")
    entry = db.scalar(
        select(DoctorTimeOff).where(
            DoctorTimeOff.id == time_off_id,
            DoctorTimeOff.doctor_id == doctor_id,
        )
    )
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Wpis urlopu nie istnieje.",
        )
    db.delete(entry)
    db.commit()
