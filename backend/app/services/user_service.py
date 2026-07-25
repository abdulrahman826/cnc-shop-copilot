"""User service: employee/admin provisioning and management.

Employees are admin-provisioned, not self-registered on first WhatsApp
contact -- role assignment (employee vs admin) must be a deliberate act,
not something anyone texting the shop's WhatsApp number gets by default.
"""

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictException, NotFoundException
from app.db.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserCreate, UserUpdate


class UserService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = UserRepository(db)

    def create_user(self, payload: UserCreate) -> User:
        if self.users.get_by_phone_number(payload.phone_number) is not None:
            raise ConflictException(
                f"A user with phone number {payload.phone_number} already exists"
            )
        user = self.users.create(
            User(name=payload.name, phone_number=payload.phone_number, role=payload.role)
        )
        self.db.commit()
        return user

    def list_users(self) -> list[User]:
        return self.users.list(limit=500)

    def update_user(self, user_id: int, payload: UserUpdate) -> User:
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundException(f"User {user_id} not found")

        if payload.name is not None:
            user.name = payload.name
        if payload.role is not None:
            user.role = payload.role
        if payload.is_active is not None:
            user.is_active = payload.is_active

        self.db.commit()
        self.db.refresh(user)
        return user
