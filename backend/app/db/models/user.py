"""User model.

Represents a shop employee or admin. "Employee" and "admin" are roles on a
single User entity, not separate tables -- everything an employee can do,
an admin can also do, plus admin-only analytics (enforced in the Phase 3
API layer, not here).

Authentication in this system flows through WhatsApp (a message only
reaches the assistant from a phone number n8n/WhatsApp has already
verified), so there is deliberately no password field -- `phone_number` is
the identity. Direct FastAPI API access (e.g. an internal admin dashboard)
will use a separate credential scheme decided in Phase 3, not a password
on this row.
"""

import enum
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Enum, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.db.models.material import Material
    from app.db.models.material_price_history import MaterialPriceHistory
    from app.db.models.quotation import Quotation


class UserRole(str, enum.Enum):
    EMPLOYEE = "employee"
    ADMIN = "admin"


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    phone_number: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=False, length=20),
        default=UserRole.EMPLOYEE,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    quotations: Mapped[list["Quotation"]] = relationship(back_populates="employee")
    materials_updated: Mapped[list["Material"]] = relationship(back_populates="updated_by")
    material_price_changes: Mapped[list["MaterialPriceHistory"]] = relationship(
        back_populates="changed_by"
    )

    def __repr__(self) -> str:
        return f"User(id={self.id!r}, phone_number={self.phone_number!r}, role={self.role!r})"
