import enum
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    return [item.value for item in enum_cls]


class UserRole(str, enum.Enum):
    PATIENT = "patient"
    DERMATOLOGIST = "dermatologist"
    ADMIN = "admin"
    RECEPTIONIST = "receptionist"


class AppointmentStatus(str, enum.Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class AttendanceStatus(str, enum.Enum):
    """Obecność odhaczana przez recepcję w planie dnia (NULL = jeszcze nie odhaczono)."""
    PRESENT = "present"
    ABSENT = "absent"


class BodySide(str, enum.Enum):
    FRONT = "front"
    BACK = "back"


class BodyFigure(str, enum.Enum):
    MALE = "male"
    FEMALE = "female"


class Sex(str, enum.Enum):
    MALE = "male"
    FEMALE = "female"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", values_callable=_enum_values)
    )
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(30))
    sex: Mapped[Sex | None] = mapped_column(
        Enum(Sex, name="user_sex", values_callable=_enum_values)
    )
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # True = hasło startowe od recepcji/admina — wymuszamy zmianę przy pierwszym logowaniu
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    # Reset hasła przez e-mail — trzymamy hash tokenu, nie sam token
    password_reset_token_hash: Mapped[str | None] = mapped_column(String(64))
    password_reset_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    patient_profile: Mapped["PatientProfile | None"] = relationship(back_populates="user")
    doctor_profile: Mapped["DoctorProfile | None"] = relationship(back_populates="user")


class PatientProfile(Base):
    __tablename__ = "patient_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    birth_date: Mapped[date | None] = mapped_column(Date)

    user: Mapped[User] = relationship(back_populates="patient_profile")
    appointments: Mapped[list["Appointment"]] = relationship(back_populates="patient")
    findings: Mapped[list["SkinFinding"]] = relationship(back_populates="patient")
    reports: Mapped[list["MedicalReport"]] = relationship(back_populates="patient")


class DoctorProfile(Base):
    __tablename__ = "doctor_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    specialization: Mapped[str] = mapped_column(String(120))
    bio: Mapped[str | None] = mapped_column(Text)

    user: Mapped[User] = relationship(back_populates="doctor_profile")
    working_hours: Mapped[list["WorkingHours"]] = relationship(back_populates="doctor")
    appointments: Mapped[list["Appointment"]] = relationship(back_populates="doctor")
    time_off: Mapped[list["DoctorTimeOff"]] = relationship(back_populates="doctor")


class WorkingHours(Base):
    __tablename__ = "working_hours"

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctor_profiles.id"))
    weekday: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)

    doctor: Mapped[DoctorProfile] = relationship(back_populates="working_hours")


class DoctorTimeOff(Base):
    """Urlop / nieobecność lekarza — w te dni system nie pokazuje wolnych terminów."""

    __tablename__ = "doctor_time_off"

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctor_profiles.id"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(String(200))

    doctor: Mapped[DoctorProfile] = relationship(back_populates="time_off")


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    duration_minutes: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))

    appointments: Mapped[list["Appointment"]] = relationship(back_populates="service")


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (Index("ix_appointments_doctor_id_start_at", "doctor_id", "start_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # NULL = wizyta telefoniczna bez konta (umówiona przez recepcję)
    patient_id: Mapped[int | None] = mapped_column(ForeignKey("patient_profiles.id"))
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctor_profiles.id"))
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[AppointmentStatus] = mapped_column(
        Enum(AppointmentStatus, name="appointment_status", values_callable=_enum_values),
        default=AppointmentStatus.PENDING,
    )
    notes: Mapped[str | None] = mapped_column(Text)
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Imię i nazwisko gościa bez konta (wizyta telefoniczna)
    guest_name: Mapped[str | None] = mapped_column(String(200))
    # Obecność odhaczana przez recepcję (NULL = nie odhaczono)
    attendance: Mapped[AttendanceStatus | None] = mapped_column(
        Enum(AttendanceStatus, name="attendance_status", values_callable=_enum_values)
    )

    patient: Mapped[PatientProfile | None] = relationship(back_populates="appointments")
    doctor: Mapped[DoctorProfile] = relationship(back_populates="appointments")
    service: Mapped[Service] = relationship(back_populates="appointments")
    findings: Mapped[list["SkinFinding"]] = relationship(back_populates="appointment")


class MedicalReport(Base):
    __tablename__ = "medical_reports"
    __table_args__ = (Index("ix_medical_reports_patient_id_created_at", "patient_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patient_profiles.id"))
    doctor_id: Mapped[int | None] = mapped_column(ForeignKey("doctor_profiles.id"))
    body_figure: Mapped[BodyFigure] = mapped_column(
        Enum(BodyFigure, name="body_figure", values_callable=_enum_values),
        default=BodyFigure.MALE,
    )
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    patient: Mapped[PatientProfile] = relationship(back_populates="reports")
    doctor: Mapped[DoctorProfile | None] = relationship()
    findings: Mapped[list["SkinFinding"]] = relationship(
        back_populates="report", order_by="SkinFinding.created_at"
    )
    photos: Mapped[list["ReportPhoto"]] = relationship(
        back_populates="report", order_by="ReportPhoto.created_at"
    )


class SkinFinding(Base):
    __tablename__ = "skin_findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patient_profiles.id"))
    report_id: Mapped[int | None] = mapped_column(
        ForeignKey("medical_reports.id", ondelete="CASCADE"), index=True
    )
    appointment_id: Mapped[int | None] = mapped_column(ForeignKey("appointments.id"))
    side: Mapped[BodySide] = mapped_column(
        Enum(BodySide, name="body_side", values_callable=_enum_values)
    )
    geometry: Mapped[dict] = mapped_column(JSONB)
    color: Mapped[str] = mapped_column(String(30))
    finding_type: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    patient: Mapped[PatientProfile] = relationship(back_populates="findings")
    report: Mapped[MedicalReport | None] = relationship(back_populates="findings")
    appointment: Mapped[Appointment | None] = relationship(back_populates="findings")
    photos: Mapped[list["FindingPhoto"]] = relationship(back_populates="finding")


class FindingPhoto(Base):
    __tablename__ = "finding_photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("skin_findings.id"))
    path: Mapped[str] = mapped_column(String(500))
    mime: Mapped[str] = mapped_column(String(100))

    finding: Mapped[SkinFinding] = relationship(back_populates="photos")


class ReportPhoto(Base):
    __tablename__ = "report_photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(
        ForeignKey("medical_reports.id", ondelete="CASCADE"), index=True
    )
    path: Mapped[str] = mapped_column(String(500))
    mime: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    report: Mapped[MedicalReport] = relationship(back_populates="photos")
