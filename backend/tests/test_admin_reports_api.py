"""Admin monthly report tests."""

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


def test_monthly_report_aggregates_revenue_profit_and_usage(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_users(db_session)

    material_response = api_client.post(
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
    assert material_response.status_code == 201

    rate_response = api_client.patch(
        "/api/v1/laser-cutting-rates/flat_per_job",
        json={"rate_value": "500.00"},
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert rate_response.status_code == 200

    quotation_response = api_client.post(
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
                    "quantity": 1,
                }
            ],
        },
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert quotation_response.status_code == 201
    final_total = quotation_response.json()["final_total"]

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
    # profit = revenue - (estimated_weight * purchase_rate); must be less than revenue
    # since purchase_rate (60) < selling_rate (75) and there's also the laser charge margin
    assert float(report["monthly_estimated_profit"]) < float(final_total)
