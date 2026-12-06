"""Pydantic schemas for user registration, login, and authenticated profile."""

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class RegisterRequest(BaseModel):
    """Input payload for POST /api/auth/register."""

    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=8, max_length=128)
    phone: str = Field(default="0300-0000000", min_length=7, max_length=30)
    area: str = Field(default="DHA", min_length=2, max_length=80)
    preferred_language: str = Field(default="English", min_length=2, max_length=30)

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Please enter a valid email address.")
        return cleaned


class LoginRequest(BaseModel):
    """Input payload for POST /api/auth/login."""

    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: str) -> str:
        return v.strip().lower()


class UserProfileResponse(BaseModel):
    """Public user profile returned to the frontend (never exposes internal customer_id)."""

    full_name: str
    email: str
    area: str
    preferred_language: str


class AuthResponse(BaseModel):
    """Token + user profile returned after login or registration."""

    token: str
    user: UserProfileResponse


class AuthMessageResponse(BaseModel):
    """Simple confirmation message for logout."""

    success: bool
    message: str
    redirect_to: Optional[str] = None
