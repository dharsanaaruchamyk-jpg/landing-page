"""Request and response schemas for user registration, login, and profile."""

from datetime import datetime
from enum import Enum
import re
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserRole(str, Enum):
    """Supported user roles for role-based access control."""

    CUSTOMER = "customer"
    ADMIN = "admin"


class UserRegisterRequest(BaseModel):
    """Payload for registering a new user account."""

    username: str = Field(..., min_length=3, max_length=50, description="Unique username")
    email: EmailStr = Field(..., description="Valid email address")
    full_name: str = Field(..., min_length=2, max_length=120, description="User's full name")
    password: str = Field(..., min_length=6, max_length=128, description="Plain-text password (min 6 chars)")
    role: UserRole = Field(
        default=UserRole.CUSTOMER,
        description="Account role: 'customer' or 'admin'",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "username": "alice_buyer",
                "email": "alice@shopdemo.com",
                "full_name": "Alice Johnson",
                "password": "StrongPassword123!",
                "role": "customer",
            }
        }
    )

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not re.match(r"^[a-zA-Z0-9_-]+$", cleaned):
            raise ValueError(
                "Username may contain only letters, numbers, underscores, and hyphens."
            )
        return cleaned

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must contain at least 2 characters.")
        return cleaned


class UserLoginRequest(BaseModel):
    """Payload for authenticating an existing user and issuing a JWT token."""

    email: str = Field(
        ...,
        min_length=3,
        max_length=255,
        description="Registered email address or username",
    )
    password: str = Field(..., min_length=1, max_length=128, description="Account password")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "email": "alice@shopdemo.com",
                "password": "StrongPassword123!",
            }
        }
    )


class UserResponse(BaseModel):
    """Public representation of a registered user (excludes password hash)."""

    id: int
    username: str
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": 1,
                "username": "alice_buyer",
                "email": "alice@shopdemo.com",
                "full_name": "Alice Johnson",
                "role": "customer",
                "is_active": True,
                "created_at": "2026-12-17T10:30:00Z",
            }
        },
    )


class TokenResponse(BaseModel):
    """JWT access token response returned upon successful login."""

    access_token: str = Field(..., description="Signed JWT Bearer access token")
    token_type: str = Field(default="bearer", description="Authorization scheme")
    expires_in: int = Field(..., description="Token lifetime in seconds")
    user: UserResponse

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "expires_in": 3600,
                "user": {
                    "id": 1,
                    "username": "alice_buyer",
                    "email": "alice@shopdemo.com",
                    "full_name": "Alice Johnson",
                    "role": "customer",
                    "is_active": True,
                    "created_at": "2026-12-17T10:30:00Z",
                },
            }
        }
    )
