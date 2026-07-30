"""Material API tests.

Covers: create (admin-only), rate updates (any employee), and price
history (admin-only).
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import User, UserRole

EMPLOYEE_PHONE = "+910000000010"
ADMIN_PHONE = "+910000000011"


def _seed_users(db_session: Session) -> None:
    db_session.add(User(name="Employee", phone_number=EMPLOYEE_PHONE, role=UserRole.EMPLOYEE))
    db_session.add(User(name="Admin", phone_number=ADMIN_PHONE, role=UserRole.ADMIN))
    db_session.commit()


def test_employee_cannot_create_material(api_client: TestClient, db_session: Session) -> None:
    _seed_users(db_session)
    response = api_client.post(
        "/api/v1/materials",
        json={
            "name": "Mild Steel",
            "density": "7.85",
            "purchase_rate": "60.00",
            "selling_rate": "75.00",
            "profit_margin": "25.00",
        },
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert response.status_code == 403


def test_admin_can_create_material_and_employee_can_update_its_rates(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_users(db_session)

    create_response = api_client.post(
        "/api/v1/materials",
        json={
            "name": "Aluminium",
            "density": "2.70",
            "purchase_rate": "200.00",
            "selling_rate": "240.00",
            "profit_margin": "20.00",
        },
        headers={"X-Employee-Phone": ADMIN_PHONE},
    )
    assert create_response.status_code == 201
    material_id = create_response.json()["id"]

    update_response = api_client.patch(
        f"/api/v1/materials/{material_id}/rates",
        json={"selling_rate": "250.00"},
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert update_response.status_code == 200
    assert update_response.json()["selling_rate"] == "250.00"
    # untouched fields survive a partial update
    assert update_response.json()["purchase_rate"] == "200.00"
    assert update_response.json()["density"] == "2.7000"


def test_employee_can_update_material_density(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_users(db_session)

    create_response = api_client.post(
        "/api/v1/materials",
        json={
            "name": "Stainless Steel",
            "density": "8.00",
            "purchase_rate": "220.00",
            "selling_rate": "260.00",
            "profit_margin": "18.00",
        },
        headers={"X-Employee-Phone": ADMIN_PHONE},
    )
    assert create_response.status_code == 201
    material_id = create_response.json()["id"]

    update_response = api_client.patch(
        f"/api/v1/materials/{material_id}/rates",
        json={"density": "7.98"},
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert update_response.status_code == 200
    assert update_response.json()["density"] == "7.9800"
    # untouched fields survive a density-only update
    assert update_response.json()["purchase_rate"] == "220.00"

    history_response = api_client.get(
        f"/api/v1/materials/{material_id}/price-history",
        headers={"X-Employee-Phone": ADMIN_PHONE},
    )
    assert history_response.status_code == 200
    assert history_response.json()[0]["density"] == "7.9800"


def test_employee_cannot_view_price_history_but_admin_can(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_users(db_session)
    create_response = api_client.post(
        "/api/v1/materials",
        json={
            "name": "Copper",
            "density": "8.96",
            "purchase_rate": "500.00",
            "selling_rate": "560.00",
            "profit_margin": "12.00",
        },
        headers={"X-Employee-Phone": ADMIN_PHONE},
    )
    material_id = create_response.json()["id"]

    api_client.patch(
        f"/api/v1/materials/{material_id}/rates",
        json={"selling_rate": "570.00"},
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )

    forbidden = api_client.get(
        f"/api/v1/materials/{material_id}/price-history",
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert forbidden.status_code == 403

    allowed = api_client.get(
        f"/api/v1/materials/{material_id}/price-history",
        headers={"X-Employee-Phone": ADMIN_PHONE},
    )
    assert allowed.status_code == 200
    assert len(allowed.json()) == 1
    assert allowed.json()[0]["selling_rate"] == "570.00"
