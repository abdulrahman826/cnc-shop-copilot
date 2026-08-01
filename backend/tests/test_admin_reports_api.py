"""Admin monthly report + dashboard tests."""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import User, UserRole

EMPLOYEE_PHONE = "+910000000030"
ADMIN_PHONE = "+910000000031"


def _seed_users(db_session: Session) -> None:
    db_session.add(User(name="Employee", phone_number=EMPLOYEE_PHONE, role=UserRole.EMPLOYEE))
    db_session.add(User(name="Admin", phone_number=ADMIN_PHONE, role=UserRole.ADMIN))
    db_session.commit()


def _seed_material(api_client: TestClient) -> None:
    response = api_client.post(
        "/api/v1/materials",
        json={
            "name": "Mild Steel",
            "density": "7.85",
            "purchase_rate": "60.00",
            "selling_rate": "75.00",
            "profit_margin": "25.00",
        },
        headers={"X-Employee-Phone": ADMIN_PHONE},
    )
    assert response.status_code == 201


def _create_quotation(api_client: TestClient, **overrides) -> dict:
    payload = {
        "customer_name": "Acme Fabricators",
        "material_name": "Mild Steel",
        "length_value": "5",
        "length_unit": "feet",
        "width_value": "4",
        "width_unit": "feet",
        "thickness": "3",
        "quantity": 2,
        "waste_percent": "10",
    }
    payload.update(overrides)
    response = api_client.post(
        "/api/v1/quotations", json=payload, headers={"X-Employee-Phone": EMPLOYEE_PHONE}
    )
    assert response.status_code == 201, response.text
    quotation = response.json()

    # Admin reports sum final_total/profit_amount, which stay at their
    # unpriced sentinel until PRICE is sent -- price every quotation here so
    # revenue/profit aggregation has something meaningful to sum.
    price_response = api_client.patch(
        f"/api/v1/quotations/{quotation['quotation_number']}/price",
        json={"selling_price_per_kg": "100.00"},
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert price_response.status_code == 200, price_response.text
    return price_response.json()


def test_monthly_report_aggregates_revenue_profit_and_usage(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_users(db_session)
    _seed_material(api_client)

    quotation = _create_quotation(api_client)
    final_total = quotation["final_total"]

    today = date.today()
    report_response = api_client.get(
        f"/api/v1/admin/reports/monthly?year={today.year}&month={today.month}",
        headers={"X-Employee-Phone": ADMIN_PHONE},
    )
    assert report_response.status_code == 200
    report = report_response.json()

    assert report["total_quotations"] == 1
    assert report["total_jobs"] == 1
    assert report["monthly_revenue"] == final_total
    assert report["most_used_material"] == "Mild Steel"
    assert report["material_usage"][0]["material_name"] == "Mild Steel"
    assert report["top_customers"][0]["customer_name"] == "Acme Fabricators"
    # flat_v2 profit is the actual quoted profit_amount, not an estimate
    assert report["monthly_estimated_profit"] == quotation["profit_amount"]


def test_dashboard_aggregates_totals_and_recent_quotations(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_users(db_session)
    _seed_material(api_client)

    first = _create_quotation(api_client, customer_name="Acme Fabricators")
    second = _create_quotation(api_client, customer_name="Beta Works")

    response = api_client.get(
        "/api/v1/admin/reports/dashboard", headers={"X-Employee-Phone": ADMIN_PHONE}
    )
    assert response.status_code == 200
    dashboard = response.json()

    assert dashboard["total_quotations"] == 2
    assert dashboard["today_quotations"] == 2
    assert dashboard["most_used_material"] == "Mild Steel"
    assert len(dashboard["recent_quotations"]) == 2
    recent_numbers = {q["quotation_number"] for q in dashboard["recent_quotations"]}
    assert recent_numbers == {first["quotation_number"], second["quotation_number"]}


def test_dashboard_requires_admin(api_client: TestClient, db_session: Session) -> None:
    _seed_users(db_session)
    response = api_client.get(
        "/api/v1/admin/reports/dashboard", headers={"X-Employee-Phone": EMPLOYEE_PHONE}
    )
    assert response.status_code == 403


def test_workbook_link_returns_public_workbook_path(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_users(db_session)
    response = api_client.get(
        "/api/v1/admin/reports/workbook", headers={"X-Employee-Phone": ADMIN_PHONE}
    )
    assert response.status_code == 200
    assert response.json()["workbook_url"].endswith(
        "/storage/v1/object/public/quotations/workbook/quotations.xlsx"
    )


def test_workbook_link_requires_admin(api_client: TestClient, db_session: Session) -> None:
    _seed_users(db_session)
    response = api_client.get(
        "/api/v1/admin/reports/workbook", headers={"X-Employee-Phone": EMPLOYEE_PHONE}
    )
    assert response.status_code == 403
