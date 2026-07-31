"""Tests for the stateless POST /quotations/estimate endpoint -- computes
the same weight/cost breakdown as quotation creation but never persists
anything (no DB row, no Excel sync, no quotation number consumed, no PDF).
Numbers match the worked example already used in test_calculations.py and
test_quotation_api.py (5ft x 4ft x 3mm mild steel, density 7.85, purchase
rate 60/kg, 10% waste)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import User, UserRole

EMPLOYEE_PHONE = "+910000000050"
ADMIN_PHONE = "+910000000051"

_ESTIMATE_PAYLOAD = {
    "material_name": "Mild Steel",
    "length_value": "5",
    "length_unit": "feet",
    "width_value": "4",
    "width_unit": "feet",
    "thickness": "3",
    "waste_percent": "10",
}


def _seed_employee(db_session: Session) -> None:
    db_session.add(User(name="Employee", phone_number=EMPLOYEE_PHONE, role=UserRole.EMPLOYEE))
    db_session.commit()


def _seed_material(api_client: TestClient, db_session: Session) -> None:
    db_session.add(User(name="Admin", phone_number=ADMIN_PHONE, role=UserRole.ADMIN))
    db_session.commit()
    response = api_client.post(
        "/api/v1/materials",
        json={
            "name": "Mild Steel",
            "density": "7.85",
            "purchase_rate": "60.00",
            "selling_rate": "100.00",
            "profit_margin": "20.00",
        },
        headers={"X-Employee-Phone": ADMIN_PHONE},
    )
    assert response.status_code == 201


def test_estimate_matches_quotation_creation_breakdown(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session)

    response = api_client.post(
        "/api/v1/quotations/estimate",
        json=_ESTIMATE_PAYLOAD,
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["area_m2"] == "1.858061"
    assert body["volume_m3"] == "0.005574183"
    assert body["net_weight"] == "43.757"
    assert body["waste_weight"] == "4.376"
    assert body["effective_weight"] == "39.381"
    assert body["material_cost"] == "2625.42"
    assert body["breakeven_cost_per_kg"] == "66.67"


def test_estimate_applies_breakeven_buffer(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session)

    payload = {**_ESTIMATE_PAYLOAD, "breakeven_buffer_amount": "10.00"}
    response = api_client.post(
        "/api/v1/quotations/estimate",
        json=payload,
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert response.status_code == 200, response.text
    assert response.json()["breakeven_cost_per_kg"] == "76.67"
    assert response.json()["material_cost"] == "2625.42"  # buffer never touches this


def test_estimate_does_not_persist_anything(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session)

    api_client.post(
        "/api/v1/quotations/estimate",
        json=_ESTIMATE_PAYLOAD,
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )

    search_response = api_client.get(
        "/api/v1/quotations", headers={"X-Employee-Phone": EMPLOYEE_PHONE}
    )
    assert search_response.status_code == 200
    assert search_response.json() == []


def test_estimate_with_unknown_material_returns_404(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)

    payload = {**_ESTIMATE_PAYLOAD, "material_name": "Unobtainium"}
    response = api_client.post(
        "/api/v1/quotations/estimate",
        json=payload,
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert response.status_code == 404
