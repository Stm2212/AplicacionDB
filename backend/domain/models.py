from datetime import UTC, datetime

from pydantic import BaseModel, Field


def _utc_now() -> datetime:
    return datetime.now(UTC)


class UserModel(BaseModel):
    id: str | None = None
    full_name: str = ""
    username: str
    email: str
    hashed_password: str
    role: str = "viewer"
    disabled: bool = False
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)


class SensorModel(BaseModel):
    id: str | None = None
    name: str
    mqtt_topic_prefix: str
    owner_id: str = "system"
    location: str | None = None
    sensor_type: str = "temperature_humidity"
    active: bool = True
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)
    deleted_at: datetime | None = None
    deleted_by: str | None = None


class SensorAuditLogModel(BaseModel):
    id: str | None = None
    sensor_id: str
    user_id: str
    action: str
    changes: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_utc_now)


class SensorDataModel(BaseModel):
    id: str | None = None
    sensor_id: str
    temperature: float
    humidity: float
    timestamp: datetime = Field(default_factory=_utc_now)


class CompanyInfoModel(BaseModel):
    id: str | None = None
    address: str = ""
    manager: str = ""
    branch: str = ""
    company_name: str = ""
    updated_at: datetime = Field(default_factory=_utc_now)
    updated_by: str = ""
