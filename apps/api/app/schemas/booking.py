import re
from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

PHONE_PATTERN = re.compile(r"^[0-9+\-\s()]{9,20}$")


class ServiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    duration_minutes: int
    price: Decimal


class ServiceUpsertRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    duration_minutes: int = Field(gt=0, le=480)
    price: Decimal = Field(gt=0, le=Decimal("99999999.99"))

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Nazwa usługi nie może być pusta.")
        return stripped


class WorkingHoursRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    weekday: int
    start_time: time
    end_time: time


class WorkingHoursEntry(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start_time: time
    end_time: time

    @model_validator(mode="after")
    def end_after_start(self) -> "WorkingHoursEntry":
        if self.end_time <= self.start_time:
            raise ValueError("Godzina końca musi być późniejsza niż początku.")
        return self


class WorkingHoursReplaceRequest(BaseModel):
    entries: list[WorkingHoursEntry] = Field(max_length=14)


class DoctorRead(BaseModel):
    id: int
    user_id: int
    first_name: str
    last_name: str
    specialization: str
    bio: str | None


class TimeSlot(BaseModel):
    start: datetime
    end: datetime


class AvailabilityResponse(BaseModel):
    doctor_id: int
    date: date
    slots: list[TimeSlot]


class AppointmentCreateRequest(BaseModel):
    doctor_id: int
    service_id: int
    start_at: datetime
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("notes")
    @classmethod
    def notes_strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class PatientSummary(BaseModel):
    id: int
    first_name: str
    last_name: str


class AppointmentRead(BaseModel):
    id: int
    start_at: datetime
    end_at: datetime
    status: Literal["pending", "confirmed", "cancelled", "completed"]
    notes: str | None
    service: ServiceRead
    doctor: DoctorRead | None = None
    patient: PatientSummary | None = None
    # Wizyta telefoniczna bez konta — nazwisko spisane przez recepcję
    guest_name: str | None = None
    # Obecność odhaczona przez recepcję (brak = jeszcze nie odhaczono)
    attendance: Literal["present", "absent"] | None = None


class AttendanceUpdateRequest(BaseModel):
    """Recepcja odhacza obecność w planie dnia (null = cofnięcie odhaczenia)."""

    attendance: Literal["present", "absent"] | None = None


class ReceptionPatientRead(BaseModel):
    """Pacjent na liście wyboru w panelu recepcji."""

    id: int
    first_name: str
    last_name: str
    email: str
    phone: str | None


class ReceptionPatientCreateRequest(BaseModel):
    """Konto pacjenta zakładane przez recepcję (np. przy telefonicznej rezerwacji)."""

    email: EmailStr
    password: str
    first_name: str
    last_name: str
    phone: str | None = None
    sex: Literal["male", "female"] | None = None
    # Domyślnie pacjent ustawia własne hasło przy pierwszym logowaniu
    must_change_password: bool = True

    @field_validator("password")
    @classmethod
    def password_is_strong(cls, value: str) -> str:
        if len(value) < 8:
            raise ValueError("Hasło musi mieć co najmniej 8 znaków.")
        if not any(char.isalpha() for char in value):
            raise ValueError("Hasło musi zawierać literę.")
        if not any(char.isdigit() for char in value):
            raise ValueError("Hasło musi zawierać cyfrę.")
        return value

    @field_validator("first_name", "last_name")
    @classmethod
    def name_not_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Pole nie może być puste.")
        return stripped

    @field_validator("phone")
    @classmethod
    def phone_looks_ok(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        stripped = value.strip()
        if not PHONE_PATTERN.match(stripped):
            raise ValueError("Nieprawidłowy numer telefonu.")
        return stripped


class ReceptionPatientUpdateRequest(BaseModel):
    """Poprawka danych pacjenta przez recepcję (literówka, nowy telefon itd.)."""

    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def name_not_empty(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Pole nie może być puste.")
        return stripped

    @field_validator("phone")
    @classmethod
    def phone_looks_ok(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        stripped = value.strip()
        if not PHONE_PATTERN.match(stripped):
            raise ValueError("Nieprawidłowy numer telefonu.")
        return stripped


class TimeOffCreateRequest(BaseModel):
    """Urlop lekarza — zamknięty zakres dni bez możliwości rezerwacji."""

    start_date: date
    end_date: date
    reason: str | None = Field(default=None, max_length=200)

    @field_validator("reason")
    @classmethod
    def reason_strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def end_not_before_start(self) -> "TimeOffCreateRequest":
        if self.end_date < self.start_date:
            raise ValueError("Data końca urlopu nie może być wcześniejsza niż początku.")
        return self


class TimeOffRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doctor_id: int
    start_date: date
    end_date: date
    reason: str | None


class ReceptionAppointmentCreateRequest(BaseModel):
    """Wizyta umawiana przez recepcję — z pacjentem z bazy albo bez konta."""

    doctor_id: int
    service_id: int
    start_at: datetime
    patient_id: int | None = None
    guest_name: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("guest_name", "notes")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def patient_or_guest_required(self) -> "ReceptionAppointmentCreateRequest":
        if self.patient_id is None and self.guest_name is None:
            raise ValueError(
                "Wybierz pacjenta z bazy albo podaj imię i nazwisko gościa."
            )
        return self


class ReminderRunResult(BaseModel):
    candidates: int
    sent: int
