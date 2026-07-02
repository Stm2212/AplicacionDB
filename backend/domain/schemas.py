from datetime import datetime
from typing import Any

from pydantic import AliasChoices, BaseModel, EmailStr, Field, field_validator

from backend.core.roles import ALL_ROLES


def _validate_mqtt_topic_prefix(value: str | None) -> str | None:
    if value is None:
        return None
    topic = value.strip()
    if not topic:
        raise ValueError("MQTT topic prefix is required")
    if any(char.isspace() for char in topic):
        raise ValueError("MQTT topic prefix cannot contain whitespace")
    if topic.endswith(("/report/temperature", "/report/humidity")):
        raise ValueError("Use only the device topic prefix, without report suffix")
    return topic


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1)


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=6)


class RefreshRequest(BaseModel):
    refresh_token: str


class UserResponse(BaseModel):
    id: str
    full_name: str = ""
    username: str
    email: str
    role: str
    disabled: bool
    created_at: datetime | None = None


class SensorCreate(BaseModel):
    name: str
    location: str | None = None
    sensor_type: str = "temperature_humidity"
    mqtt_topic_prefix: str

    @field_validator("mqtt_topic_prefix")
    @classmethod
    def validate_mqtt_topic_prefix(cls, value: str) -> str:
        return _validate_mqtt_topic_prefix(value)


class SensorUpdate(BaseModel):
    name: str | None = None
    location: str | None = None
    sensor_type: str | None = None
    mqtt_topic_prefix: str | None = None
    active: bool | None = None

    @field_validator("mqtt_topic_prefix")
    @classmethod
    def validate_mqtt_topic_prefix(cls, value: str | None) -> str | None:
        return _validate_mqtt_topic_prefix(value)


class SensorResponse(BaseModel):
    id: str
    name: str
    location: str | None = None
    sensor_type: str
    mqtt_topic_prefix: str
    owner_id: str = "system"
    active: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SensorDataCreate(BaseModel):
    sensor_id: str
    temperature: float = Field(..., ge=-50, le=150)
    humidity: float = Field(..., ge=0, le=100)


class SensorDataResponse(BaseModel):
    id: str
    sensor_id: str
    temperature: float
    humidity: float
    timestamp: datetime


class DataExportParams(BaseModel):
    sensor_id: str | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None
    output_format: str = Field(
        "json",
        validation_alias=AliasChoices("output_format", "format"),
        pattern="^(json|csv)$",
    )


class DashboardStats(BaseModel):
    latest_temperature: float
    latest_humidity: float
    avg_temperature: float = 0.0
    avg_humidity: float = 0.0
    total_readings: int
    active_sensors: int
    last_update: datetime | None = None


class PaginatedResponse(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int
    total_pages: int


class SensorStatsResponse(BaseModel):
    sensor_id: str
    sensor_name: str
    total_readings: int
    latest_temperature: float | None = None
    latest_humidity: float | None = None
    last_update: str | None = None


class PurgeRequest(BaseModel):
    keep_last: int = Field(5, ge=0)
    sensor_id: str | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=255)
    username: str | None = Field(None, min_length=3, max_length=50)
    email: EmailStr | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=6)


class CreateUserByAdmin(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=6)
    role: str = "viewer"

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v not in ALL_ROLES:
            raise ValueError(f"Invalid role '{v}'. Must be one of: {', '.join(ALL_ROLES)}")
        return v


class UpdateUserByAdmin(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=255)
    username: str | None = Field(None, min_length=3, max_length=50)
    email: EmailStr | None = None
    role: str | None = None
    disabled: bool | None = None

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str | None) -> str | None:
        if v is not None and v not in ALL_ROLES:
            raise ValueError(f"Invalid role '{v}'. Must be one of: {', '.join(ALL_ROLES)}")
        return v


class MessageResponse(BaseModel):
    message: str


class CompanyInfoUpdate(BaseModel):
    address: str | None = None
    manager: str | None = None
    branch: str | None = None
    company_name: str | None = None


class CompanyInfoResponse(BaseModel):
    address: str
    manager: str
    branch: str
    company_name: str
    updated_at: datetime | None = None
    updated_by: str = ""
