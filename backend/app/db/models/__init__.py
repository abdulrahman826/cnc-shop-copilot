"""Model registry.

Every model module must be imported here so that (a) `Base.metadata`
contains every table for Alembic autogenerate/`create_all`, and (b) forward
references between models (e.g. `Mapped["Quotation"]`) resolve correctly.
"""

from app.db.models.design import Design
from app.db.models.laser_cutting_rate import LaserChargeMethod, LaserCuttingRate
from app.db.models.laser_cutting_rate_history import LaserCuttingRateHistory
from app.db.models.material import Material
from app.db.models.material_price_history import MaterialPriceHistory
from app.db.models.quotation import Quotation
from app.db.models.user import User, UserRole

__all__ = [
    "Design",
    "LaserChargeMethod",
    "LaserCuttingRate",
    "LaserCuttingRateHistory",
    "Material",
    "MaterialPriceHistory",
    "Quotation",
    "User",
    "UserRole",
]
