"""Quotation API tests: flat-formula (pricing_model == "flat_v2") creation,
calculation correctness, search, edit, duplicate, and file attachment.

Excel export and PDF generation are exercised here only for their
best-effort, non-blocking behavior (no real Supabase Storage is configured
in tests, so both silently no-op) -- see test_excel_export_service.py and
test_pdf_service.py for their actual logic, tested directly against a
mocked StorageClient.
"""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import User, UserRole

EMPLOYEE_PHONE = "+910000000020"
HEADERS = {"X-Employee-Phone": EMPLOYEE_PHONE}


def _seed_employee(db_session: Session) -> None:
    db_session.add(User(name="Employee", phone_number=EMPLOYEE_PHONE, role=UserRole.EMPLOYEE))
    db_session.commit()


def _seed_material(
    api_client: TestClient,
    db_session: Session,
    *,
    name: str,
    density: str = "7.85",
    selling_rate: str,
    profit_margin: str = "20.00",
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
            "profit_margin": profit_margin,
        },
        headers={"X-Employee-Phone": "+910000000021"},
    )
    assert response.status_code == 201


def _create_quotation(api_client: TestClient, **overrides) -> dict:
    payload = {
        "customer_name": "Acme Fabricators",
        "customer_phone": "9876543210",
        "material_name": "Mild Steel",
        "thickness": "5",
        "net_weight": "10",
        "waste_percent": "10",
        "laser_charges": "500",
        "other_charges": "100",
        "remarks": "urgent job",
    }
    payload.update(overrides)
    response = api_client.post("/api/v1/quotations", json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_quotation_flat_formula(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel", selling_rate="60.00")

    body = _create_quotation(api_client)

    # effective_weight = 10 * 1.10 = 11.000
    # material_cost = 11.000 * 60 = 660.00
    # subtotal = 660.00 + 500 + 100 = 1260.00
    # profit = 1260.00 * 0.20 = 252.00
    # final_total = 1260.00 + 252.00 = 1512.00
    assert body["pricing_model"] == "flat_v2"
    assert body["quotation_number"].startswith("Q")
    assert not body["quotation_number"].startswith("Q-")
    assert body["effective_weight"] == "11.000"
    assert body["material_cost"] == "660.00"
    assert body["subtotal"] == "1260.00"
    assert body["profit_amount"] == "252.00"
    assert body["final_total"] == "1512.00"
    assert body["material_name"] == "Mild Steel"
    assert body["design_file_url"] is None
    assert body["image_url"] is None


def test_create_quotation_with_rate_and_margin_override(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(
        api_client, db_session, name="Aluminium", selling_rate="240.00", profit_margin="20.00"
    )

    body = _create_quotation(
        api_client,
        material_name="Aluminium",
        net_weight="5",
        waste_percent="0",
        rate="200.00",
        margin="30.00",
        laser_charges="0",
        other_charges="0",
    )

    # material_rate override (200, not the stored 240) and margin override (30, not 20)
    assert body["material_rate"] == "200.00"
    assert body["profit_margin"] == "30.00"
    assert body["material_cost"] == "1000.00"  # 5 * 200
    assert body["subtotal"] == "1000.00"
    assert body["profit_amount"] == "300.00"  # 1000 * 0.30
    assert body["final_total"] == "1300.00"


def test_create_quotation_with_unknown_material_returns_404(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)

    response = api_client.post(
        "/api/v1/quotations",
        json={
            "customer_name": "Nobody",
            "material_name": "Unobtainium",
            "thickness": "3",
            "net_weight": "5",
            "waste_percent": "10",
            "laser_charges": "50",
        },
        headers=HEADERS,
    )
    assert response.status_code == 404


def test_search_and_get_quotation(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Stainless Steel", selling_rate="220.00")

    body = _create_quotation(
        api_client, customer_name="Sharma Industries", material_name="Stainless Steel"
    )
    quotation_number = body["quotation_number"]

    search_response = api_client.get(
        "/api/v1/quotations", params={"customer_name": "sharma"}, headers=HEADERS
    )
    assert search_response.status_code == 200
    assert len(search_response.json()) == 1

    phone_search = api_client.get(
        "/api/v1/quotations", params={"customer_phone": "9876543210"}, headers=HEADERS
    )
    assert len(phone_search.json()) == 1

    material_search = api_client.get(
        "/api/v1/quotations", params={"material_name": "stainless"}, headers=HEADERS
    )
    assert len(material_search.json()) == 1

    get_response = api_client.get(f"/api/v1/quotations/{quotation_number}", headers=HEADERS)
    assert get_response.status_code == 200
    assert get_response.json()["quotation_number"] == quotation_number

    missing_response = api_client.get("/api/v1/quotations/Q9999", headers=HEADERS)
    assert missing_response.status_code == 404


def test_attach_files_never_clobbers_sibling_field(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel", selling_rate="60.00")
    body = _create_quotation(api_client)
    quotation_number = body["quotation_number"]

    first = api_client.patch(
        f"/api/v1/quotations/{quotation_number}/files",
        json={"design_file_url": "https://example.com/design.dxf"},
        headers=HEADERS,
    )
    assert first.status_code == 200
    assert first.json()["design_file_url"] == "https://example.com/design.dxf"
    assert first.json()["image_url"] is None

    second = api_client.patch(
        f"/api/v1/quotations/{quotation_number}/files",
        json={"image_url": "https://example.com/image.jpg"},
        headers=HEADERS,
    )
    assert second.status_code == 200
    assert second.json()["design_file_url"] == "https://example.com/design.dxf"
    assert second.json()["image_url"] == "https://example.com/image.jpg"


def test_edit_quotation_recomputes_totals(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel", selling_rate="60.00")
    body = _create_quotation(api_client, net_weight="10", waste_percent="10")
    quotation_number = body["quotation_number"]

    response = api_client.patch(
        f"/api/v1/quotations/{quotation_number}",
        json={"net_weight": "20", "waste_percent": "0"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    edited = response.json()

    # effective_weight = 20 * 1.00 = 20.000; material_cost = 20 * 60 = 1200.00
    # subtotal = 1200 + 500 + 100 = 1800.00; profit = 1800 * 0.20 = 360.00
    assert edited["effective_weight"] == "20.000"
    assert edited["material_cost"] == "1200.00"
    assert edited["final_total"] == "2160.00"
    assert edited["quotation_number"] == quotation_number  # edit in place, no renumbering


def test_edit_quotation_keeps_rate_override_when_unrelated_field_changes(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel", selling_rate="60.00")
    body = _create_quotation(api_client, rate="55.00")
    quotation_number = body["quotation_number"]
    assert body["material_rate"] == "55.00"

    response = api_client.patch(
        f"/api/v1/quotations/{quotation_number}",
        json={"remarks": "updated remark"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    # rate override must survive an unrelated field edit, not silently reset
    # to the material's current stored rate.
    assert response.json()["material_rate"] == "55.00"


def test_duplicate_quotation_snapshots_commercial_fields(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel", selling_rate="60.00")
    body = _create_quotation(api_client)
    quotation_number = body["quotation_number"]

    response = api_client.post(
        f"/api/v1/quotations/{quotation_number}/duplicate", headers=HEADERS
    )
    assert response.status_code == 201
    duplicate = response.json()

    assert duplicate["quotation_number"] != quotation_number
    assert duplicate["final_total"] == body["final_total"]
    assert duplicate["material_cost"] == body["material_cost"]
    # a duplicate is a fresh job -- no carried-over files
    assert duplicate["design_file_url"] is None
    assert duplicate["image_url"] is None


def test_edit_and_duplicate_rejected_for_legacy_quotation(
    api_client: TestClient, db_session: Session
) -> None:
    """A legacy_v1 row (simulated directly, since nothing creates new ones
    anymore) must reject EDIT/DUPLICATE with a clean error, not a crash."""
    from app.db.models.laser_cutting_rate import LaserChargeMethod
    from app.db.models.quotation import Quotation

    _seed_employee(db_session)
    employee = db_session.query(User).filter_by(phone_number=EMPLOYEE_PHONE).one()
    legacy = Quotation(
        quotation_number="Q-2026-0001",
        pricing_model="legacy_v1",
        customer_name="Legacy Customer",
        employee=employee,
        laser_charge_method=LaserChargeMethod.FLAT_PER_JOB,
        laser_rate_value=Decimal("500.00"),
        laser_charge_total=Decimal("500.00"),
        final_total=Decimal("500.00"),
    )
    db_session.add(legacy)
    db_session.commit()

    edit_response = api_client.patch(
        "/api/v1/quotations/Q-2026-0001", json={"remarks": "nope"}, headers=HEADERS
    )
    assert edit_response.status_code == 422

    duplicate_response = api_client.post(
        "/api/v1/quotations/Q-2026-0001/duplicate", headers=HEADERS
    )
    assert duplicate_response.status_code == 422

    # legacy rows still read correctly
    get_response = api_client.get("/api/v1/quotations/Q-2026-0001", headers=HEADERS)
    assert get_response.status_code == 200
    assert get_response.json()["pricing_model"] == "legacy_v1"
