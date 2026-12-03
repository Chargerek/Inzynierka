import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator

PHONE_PATTERN = re.compile(r"^[0-9+\-\s()]{9,20}$")


def validate_password_strength(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Hasło musi mieć co najmniej 8 znaków.")
    if not any(char.isalpha() for char in value):
        raise ValueError("Hasło musi zawierać literę.")
    if not any(char.isdigit() for char in value):
        raise ValueError("Hasło musi zawierać cyfrę.")
    return value


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    first_name: str
    last_name: str
    phone: str | None = None
    sex: Literal["male", "female"]
    consent_accepted: bool

    @field_validator("consent_accepted")
    @classmethod
    def consent_required(cls, value: bool) -> bool:
        if not value:
            raise ValueError(
                "Zgoda na przetwarzanie danych osobowych jest wymagana."
            )
        return value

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


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ChangePasswordRequest(BaseModel):
    """Zmiana hasła przez zalogowanego użytkownika (w tym wymuszona po 1. logowaniu)."""

    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_is_strong(cls, value: str) -> str:
        return validate_password_strength(value)


class ForgotPasswordRequest(BaseModel):
    """Prośba o link do resetu hasła — zawsze 200, żeby nie zdradzać istnienia konta."""

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_is_strong(cls, value: str) -> str:
        return validate_password_strength(value)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    role: Literal["patient", "dermatologist", "admin", "receptionist"]
    first_name: str
    last_name: str
    phone: str | None
    sex: Literal["male", "female"] | None = None
    must_change_password: bool = False


class AdminUserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    role: Literal["patient", "dermatologist", "admin", "receptionist"]
    first_name: str
    last_name: str
    phone: str | None
    sex: Literal["male", "female"] | None = None
    created_at: datetime


class AdminUserCreateRequest(BaseModel):
    """Tworzenie konta przez administratora (dowolna rola)."""

    email: EmailStr
    password: str
    first_name: str
    last_name: str
    phone: str | None = None
    role: Literal["patient", "dermatologist", "admin", "receptionist"]
    sex: Literal["male", "female"] | None = None
    specialization: str = "Dermatologia"
    bio: str | None = None
    # Wymuś ustawienie własnego hasła przy pierwszym logowaniu
    must_change_password: bool = False

    @field_validator("password")
    @classmethod
    def password_is_strong(cls, value: str) -> str:
        return validate_password_strength(value)

    @field_validator("first_name", "last_name", "specialization")
    @classmethod
    def not_empty(cls, value: str) -> str:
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


class AdminUserUpdateRequest(BaseModel):
    """Edycja konta przez administratora — zmieniane są tylko przesłane pola."""

    first_name: str | None = None
    last_name: str | None = None
    email: EmailStr | None = None
    phone: str | None = None
    sex: Literal["male", "female"] | None = None
    # Opcjonalny reset hasła — użytkownik ustawi własne przy następnym logowaniu
    new_password: str | None = None
    must_change_password: bool | None = None

    @field_validator("new_password")
    @classmethod
    def password_is_strong(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_password_strength(value)

    @field_validator("first_name", "last_name")
    @classmethod
    def not_empty(cls, value: str | None) -> str | None:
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


class AdminDoctorUpdateRequest(BaseModel):
    """Edycja profilu lekarza (specjalizacja, bio) przez administratora."""

    specialization: str | None = None
    bio: str | None = None

    @field_validator("specialization")
    @classmethod
    def specialization_not_empty(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Pole nie może być puste.")
        return stripped

    @field_validator("bio")
    @classmethod
    def bio_strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class AdminPatientUpdateRequest(BaseModel):
    """Edycja danych pacjenta przez administratora."""

    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    sex: Literal["male", "female"] | None = None
    birth_date: date | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def not_empty(cls, value: str | None) -> str | None:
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


class AdminPatientRead(BaseModel):
    """Karta pacjenta dla administratora (dane kontaktowe i statystyki)."""

    id: int
    user_id: int
    first_name: str
    last_name: str
    email: EmailStr
    phone: str | None
    sex: Literal["male", "female"] | None
    birth_date: date | None
    created_at: datetime
    appointments_count: int = 0
    reports_count: int = 0


class DoctorCreateRequest(BaseModel):
    email: EmailStr
    password: str
    first_name: str
    last_name: str
    phone: str | None = None
    specialization: str = "Dermatologia"
    bio: str | None = None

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

    @field_validator("first_name", "last_name", "specialization")
    @classmethod
    def not_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Pole nie może być puste.")
        return stripped
