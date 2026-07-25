"""Quotation API tests: end-to-end creation, calculation correctness, search."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import User, UserRole

EMPLOYEE_PHONE = "+910000000020"
HEADERS = {"X-Employee-Phone": EMPLOYEE_PHONE}


def _seed_employee(db_session: Session) -> None:
    db_session.add(User(name="Employee", phone_number=EMPLOYEE_PHONE, role=UserRole.EMPLOYEE))
    db_session.commit()


def _seed_admin_and_material(
    api_client: TestClient, db_session: Session, *, name: str, density: str, selling_rate: str
) -> None:
    db_session.add(User(name="Admin", phone_number="+910000000021", role=UserRole.ADMIN))
    db_session.commit()
    response = api_client.post(
        "/api/v1/materials",
        json={
            "name": name,
            "density": density,
            "purchase_rate": "50.00",
            "selling_rate": selling_rate,
            "profit_margin": "20.00",
        },
        headers={"X-Employee-Phone": "+910000000021"},
    )
    assert response.status_code == 201


def _set_laser_rate(api_client: TestClient, method: str, rate_value: str) -> None:
    response = api_client.patch(
        f"/api/v1/laser-cutting-rates/{method}", json={"rate_value": rate_value}, headers=HEADERS
    )
    assert response.status_code == 200


def test_create_quotation_flat_per_job(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_admin_and_material(
        api_client, db_session, name="Mild Steel", density="7.85", selling_rate="75.00"
    )
    _set_laser_rate(api_client, "flat_per_job", "500.00")

    response = api_client.post(
        "/api/v1/quotations",
        json={
            "customer_name": "Acme Fabricators",
            "laser_charge_method": "flat_per_job",
            "designs": [
                {
                    "material_name": "Mild Steel",
                    "uploaded_file_url": "https://example.com/d1.dxf",
                    "thickness": "3",
                    "length": "1000",
                    "width": "500",
                    "quantity": 2,
                }
            ],
        },
        headers=HEADERS,
    )
    assert response.status_code == 201
    body = response.json()

    # weight = 1000*500*3*7.85 / 1_000_000 = 11.775 kg
    # material_cost = 11.775 * 75 = 883.13 (rounded)
    assert body["designs"][0]["estimated_weight"] == "11.775"
    assert body["designs"][0]["material_cost"] == "883.13"
    assert body["laser_charge_total"] == "500.00"
    assert body["final_total"] == "1383.13"
    assert body["quotation_number"].startswith("Q-")


def test_create_quotation_per_kg_across_multiple_designs(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_admin_and_material(
        api_client, db_session, name="Aluminium", density="2.70", selling_rate="240.00"
    )
    _set_laser_rate(api_client, "per_kg", "10.00")

    response = api_client.post(
        "/api/v1/quotations",
        json={
            "customer_name": "Beta Works",
            "laser_charge_method": "per_kg",
            "designs": [
                {
                    "material_name": "Aluminium",
                    "uploaded_file_url": "https://example.com/d1.dxf",
                    "thickness": "2",
                    "length": "400",
                    "width": "300",
                    "quantity": 1,
                },
                {
                    "material_name": "Aluminium",
                    "uploaded_file_url": "https://example.com/d2.dxf",
                    "thickness": "2",
                    "length": "400",
                    "width": "300",
                    "quantity": 1,
                    "metal_area_ratio": "0.5",
                },
            ],
        },
        headers=HEADERS,
    )
    assert response.status_code == 201
    body = response.json()

    weight_1 = Decimal(body["designs"][0]["estimated_weight"])
    weight_2 = Decimal(body["designs"][1]["estimated_weight"])
    assert weight_2 == (weight_1 / 2).quantize(Decimal("0.001"))

    expected_laser_total = ((weight_1 + weight_2) * Decimal("10.00")).quantize(Decimal("0.01"))
    assert Decimal(body["laser_charge_total"]) == expected_laser_total

    expected_final = (
        Decimal(body["designs"][0]["material_cost"])
        + Decimal(body["designs"][1]["material_cost"])
        + expected_laser_total
    )
    assert Decimal(body["final_total"]) == expected_final


def test_create_quotation_with_unknown_material_returns_404(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _set_laser_rate(api_client, "flat_per_job", "500.00")

    response = api_client.post(
        "/api/v1/quotations",
        json={
            "customer_name": "Nobody",
            "laser_charge_method": "flat_per_job",
            "designs": [
                {
                    "material_name": "Unobtainium",
                    "uploaded_file_url": "https://example.com/d1.dxf",
                    "thickness": "3",
                    "length": "1000",
                    "width": "500",
                    "quantity": 1,
                }
            ],
        },
        headers=HEADERS,
    )
    assert response.status_code == 404


def test_create_quotation_without_laser_rate_configured_returns_404(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_admin_and_material(
        api_client, db_session, name="Brass", density="8.50", selling_rate="350.00"
    )

    response = api_client.post(
        "/api/v1/quotations",
        json={
            "customer_name": "Nobody",
            "laser_charge_method": "per_sheet",
            "designs": [
                {
                    "material_name": "Brass",
                    "uploaded_file_url": "https://example.com/d1.dxf",
                    "thickness": "3",
                    "length": "1000",
                    "width": "500",
                    "quantity": 1,
                }
            ],
        },
        headers=HEADERS,
    )
    assert response.status_code == 404


def test_search_and_get_quotation(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_admin_and_material(
        api_client, db_session, name="Stainless Steel", density="8.00", selling_rate="220.00"
    )
    _set_laser_rate(api_client, "flat_per_design", "50.00")

    create_response = api_client.post(
        "/api/v1/quotations",
        json={
            "customer_name": "Sharma Industries",
            "laser_charge_method": "flat_per_design",
            "designs": [
                {
                    "material_name": "Stainless Steel",
                    "uploaded_file_url": "https://example.com/d1.dxf",
                    "thickness": "2",
                    "length": "300",
                    "width": "300",
                    "quantity": 5,
                }
            ],
        },
        headers=HEADERS,
    )
    quotation_number = create_response.json()["quotation_number"]

    search_response = api_client.get(
        "/api/v1/quotations", params={"customer_name": "sharma"}, headers=HEADERS
    )
    assert search_response.status_code == 200
    assert len(search_response.json()) == 1

    get_response = api_client.get(f"/api/v1/quotations/{quotation_number}", headers=HEADERS)
    assert get_response.status_code == 200
    assert get_response.json()["quotation_number"] == quotation_number

    missing_response = api_client.get("/api/v1/quotations/Q-2099-9999", headers=HEADERS)
    assert missing_response.status_code == 404
