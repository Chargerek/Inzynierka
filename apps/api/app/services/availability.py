from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models import (
    Appointment,
    AppointmentStatus,
    DoctorProfile,
    DoctorTimeOff,
    WorkingHours,
)

BLOCKING_STATUSES = (AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED)

SLOT_STEP_MINUTES = 15
BOOKING_HORIZON_DAYS = 60

# Godziny pracy lekarza ustawia się w czasie lokalnym gabinetu (Polska) —
# sloty liczymy w tej strefie, a w bazie trzymamy je jako timestamptz (UTC).
CLINIC_TZ = ZoneInfo("Europe/Warsaw")


def get_doctor(db: Session, doctor_id: int, *, for_update: bool = False) -> DoctorProfile | None:
    statement = select(DoctorProfile).where(DoctorProfile.id == doctor_id)
    if for_update:
        # Blokada wiersza lekarza serializuje rezerwacje — dwa równoległe
        # żądania nie umówią nikogo na ten sam termin.
        statement = statement.with_for_update()
    return db.scalar(statement)


def list_doctors(db: Session) -> list[DoctorProfile]:
    return list(
        db.scalars(
            select(DoctorProfile)
            .join(DoctorProfile.user)
            .order_by(DoctorProfile.id)
        )
    )


def list_appointments_in_range(
    db: Session,
    doctor_id: int,
    day: date,
) -> list[Appointment]:
    # „day" to data lokalna gabinetu — granice doby liczymy w czasie warszawskim
    day_start = datetime.combine(day, time.min, tzinfo=CLINIC_TZ)
    day_end = day_start + timedelta(days=1)
    return list(
        db.scalars(
            select(Appointment)
            .where(
                and_(
                    Appointment.doctor_id == doctor_id,
                    Appointment.status.in_(BLOCKING_STATUSES),
                    Appointment.start_at < day_end,
                    Appointment.end_at > day_start,
                )
            )
            .order_by(Appointment.start_at)
        )
    )


def is_day_off(db: Session, doctor_id: int, day: date) -> bool:
    """Czy lekarz ma tego dnia urlop / nieobecność."""
    return (
        db.scalar(
            select(DoctorTimeOff.id).where(
                and_(
                    DoctorTimeOff.doctor_id == doctor_id,
                    DoctorTimeOff.start_date <= day,
                    DoctorTimeOff.end_date >= day,
                )
            )
        )
        is not None
    )


def get_available_slots(
    db: Session,
    doctor: DoctorProfile,
    day: date,
    duration_minutes: int,
) -> list[tuple[datetime, datetime]]:
    if is_day_off(db, doctor.id, day):
        return []
    weekday = day.weekday()
    working_hours = [
        wh
        for wh in db.scalars(
            select(WorkingHours).where(
                and_(
                    WorkingHours.doctor_id == doctor.id,
                    WorkingHours.weekday == weekday,
                )
            )
        )
    ]
    if not working_hours:
        return []

    busy = list_appointments_in_range(db, doctor.id, day)
    now = datetime.now(timezone.utc)
    max_start = now + timedelta(days=BOOKING_HORIZON_DAYS)
    step = timedelta(minutes=SLOT_STEP_MINUTES)
    duration = timedelta(minutes=duration_minutes)

    slots: list[tuple[datetime, datetime]] = []
    for wh in working_hours:
        window_start = datetime.combine(day, wh.start_time, tzinfo=CLINIC_TZ)
        window_end = datetime.combine(day, wh.end_time, tzinfo=CLINIC_TZ)
        cursor = window_start
        while cursor + duration <= window_end:
            candidate_end = cursor + duration
            if cursor >= now and cursor <= max_start and not _overlaps(cursor, candidate_end, busy):
                slots.append((cursor, candidate_end))
            cursor += step
    return slots


def is_slot_available(
    db: Session,
    doctor: DoctorProfile,
    start_at: datetime,
    duration_minutes: int,
) -> bool:
    if start_at.tzinfo is None:
        start_at = start_at.replace(tzinfo=timezone.utc)
    end_at = start_at + timedelta(minutes=duration_minutes)
    if start_at < datetime.now(timezone.utc):
        return False
    if start_at > datetime.now(timezone.utc) + timedelta(days=BOOKING_HORIZON_DAYS):
        return False
    # Data, dzień tygodnia i godziny graniczne oceniamy w czasie lokalnym gabinetu
    local_start = start_at.astimezone(CLINIC_TZ)
    local_end = end_at.astimezone(CLINIC_TZ)
    if is_day_off(db, doctor.id, local_start.date()):
        return False

    weekday = local_start.weekday()
    working_hours = db.scalars(
        select(WorkingHours).where(
            and_(
                WorkingHours.doctor_id == doctor.id,
                WorkingHours.weekday == weekday,
            )
        )
    )
    start_time = local_start.time()
    end_time = local_end.time()
    within = any(
        wh.start_time <= start_time and end_time <= wh.end_time
        for wh in working_hours
    )
    if not within:
        return False

    busy = list_appointments_in_range(db, doctor.id, local_start.date())
    return not _overlaps(start_at, end_at, busy)


def has_conflict(
    db: Session,
    doctor_id: int,
    start_at: datetime,
    end_at: datetime,
    exclude_appointment_id: int | None = None,
) -> bool:
    statement = select(Appointment.id).where(
        and_(
            Appointment.doctor_id == doctor_id,
            Appointment.status.in_(BLOCKING_STATUSES),
            Appointment.start_at < end_at,
            Appointment.end_at > start_at,
        )
    )
    if exclude_appointment_id is not None:
        statement = statement.where(Appointment.id != exclude_appointment_id)
    return db.scalar(statement) is not None


def _overlaps(
    start: datetime,
    end: datetime,
    appointments: list[Appointment],
) -> bool:
    return any(
        start < appointment.end_at and end > appointment.start_at
        for appointment in appointments
    )
