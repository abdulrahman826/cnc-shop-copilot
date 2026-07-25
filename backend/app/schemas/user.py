"""User schemas."""

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.user import UserRole


class UserBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone_number: str = Field(min_length=5, max_length=20)
    role: UserRole = UserRole.EMPLOYEE


class UserCreate(UserBase):
    pass


class UserUpdate(BaseModel):
    """Partial update -- admin can change role/name or deactivate a user."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    role: UserRole | None = None
    is_active: bool | None = None


class UserRead(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
