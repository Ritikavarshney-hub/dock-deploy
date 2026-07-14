import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, ConfigDict, field_validator

from app.models import DeploymentStatus, Framework, SourceType, UserRole


class UserCreate(BaseModel):
    email: EmailStr
    password: str
    name: str | None = None

    @field_validator("password")
    @classmethod
    def password_length(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("password must be at least 8 characters")
        if len(v.encode("utf-8")) > 72:
            raise ValueError("password must be at most 72 bytes (bcrypt limit)")
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str | None
    role: UserRole
    created_at: datetime


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AccessToken(BaseModel):
    access_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class DeploymentCreate(BaseModel):
    name: str
    image_tag: str
    port: int
    source_type: SourceType = SourceType.dockerfile
    framework: Framework = Framework.custom
    repo_url: str | None = None


class DeploymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    repo_url: str | None
    source_type: SourceType
    framework: Framework
    container_id: str | None
    image_tag: str
    image_digest: str | None
    port: int
    status: DeploymentStatus
    started_at: datetime | None
    stopped_at: datetime | None
    last_health_check: datetime | None
    created_at: datetime


class LogsOut(BaseModel):
    logs: str


class StatsOut(BaseModel):
    cpu_percent: float
    ram_usage_mb: float
    ram_limit_mb: float
    ram_percent: float
