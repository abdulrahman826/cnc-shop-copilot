"""Quotation API tests: flat-formula (pricing_model == "flat_v2") creation,
dimension-based weight/cost calculation correctness, the two-step PRICE
flow, CHARGED tracking, search, edit, duplicate, and file attachment.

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

# 5ft x 4ft x 3mm, density 7.85 g/cm3, purchase_rate 60/kg, 10% waste, qty 2
# -- matches the hand-worked example in tests/test_calculations.py.
WEIGHT_BEFORE_WASTE = "43.757"
WASTE_WEIGHT = "4.376"
FINAL_ESTIMATED_WEIGHT = "39.381"
ORIGINAL_SHEET_COST = "2625.42"
BREAKEVEN_COST_PER_KG = "66.67"


def _seed_employee(db_session: Session) -> None:
    db_session.add(User(name="Employee", phone_number=EMPLOYEE_PHONE, role=UserRole.EMPLOYEE))
    db_session.commit()


def _seed_material(
    api_client: TestClient,
    db_session: Session,
    *,
    name: str,
    density: str = "7.85",
    purchase_rate: str = "60.00",
    selling_rate: str = "100.00",
    profit_margin: str = "20.00",
) -> None:
    if db_session.query(User).filter_by(phone_number="+910000000021").first() is None:
        db_session.add(User(name="Admin", phone_number="+910000000021", role=UserRole.ADMIN))
        db_session.commit()
    response = api_client.post(
        "/api/v1/materials",
        json={
            "name": name,
            "density": density,
            "purchase_rate": purchase_rate,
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
        "length_value": "5",
        "length_unit": "feet",
        "width_value": "4",
        "width_unit": "feet",
        "thickness": "3",
        "quantity": 2,
        "waste_percent": "10",
        "remarks": "urgent job",
    }
    payload.update(overrides)
    response = api_client.post("/api/v1/quotations", json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def _price_quotation(
    api_client: TestClient, quotation_number: str, selling_price_per_kg: str
) -> dict:
    response = api_client.patch(
        f"/api/v1/quotations/{quotation_number}/price",
        json={"selling_price_per_kg": selling_price_per_kg},
        headers=HEADERS,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_create_quotation_computes_weight_and_cost_but_stays_unpriced(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")

    body = _create_quotation(api_client)

    assert body["pricing_model"] == "flat_v2"
    assert body["quotation_number"].startswith("Q")
    assert not body["quotation_number"].startswith("Q-")
    assert body["area_m2"] == "1.858061"
    assert body["volume_m3"] == "0.005574183"
    assert body["net_weight"] == WEIGHT_BEFORE_WASTE
    assert body["waste_weight"] == WASTE_WEIGHT
    assert body["effective_weight"] == FINAL_ESTIMATED_WEIGHT
    assert body["material_rate"] == "60.00"
    assert body["material_cost"] == ORIGINAL_SHEET_COST
    assert body["subtotal"] == BREAKEVEN_COST_PER_KG
    assert body["selling_price_per_kg"] is None
    assert Decimal(body["final_total"]) == 0
    assert body["pdf_url"] is None
    assert body["design_file_url"] is None
    assert body["image_url"] is None


def test_create_quotation_with_unknown_material_returns_404(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)

    response = api_client.post(
        "/api/v1/quotations",
        json={
            "customer_name": "Nobody",
            "material_name": "Unobtainium",
            "length_value": "5",
            "length_unit": "feet",
            "width_value": "4",
            "width_unit": "feet",
            "thickness": "3",
            "quantity": 1,
            "waste_percent": "10",
        },
        headers=HEADERS,
    )
    assert response.status_code == 404


def test_create_quotation_with_breakeven_buffer_amount(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")

    body = _create_quotation(api_client, breakeven_buffer_amount="10.00")

    assert body["subtotal"] == "76.67"  # BREAKEVEN_COST_PER_KG "66.67" + 10.00 buffer
    assert body["material_cost"] == ORIGINAL_SHEET_COST  # unaffected by the buffer


def test_edit_quotation_before_pricing_applies_breakeven_buffer_amount(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")
    body = _create_quotation(api_client)

    response = api_client.patch(
        f"/api/v1/quotations/{body['quotation_number']}",
        json={"breakeven_buffer_amount": "5.00"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["subtotal"] == "71.67"  # "66.67" + 5.00


def test_create_quotation_rejects_waste_percent_of_100_or_more(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")

    response = api_client.post(
        "/api/v1/quotations",
        json={
            "customer_name": "Acme",
            "material_name": "Mild Steel",
            "length_value": "5",
            "length_unit": "feet",
            "width_value": "4",
            "width_unit": "feet",
            "thickness": "3",
            "quantity": 1,
            "waste_percent": "100",
        },
        headers=HEADERS,
    )
    assert response.status_code == 422


def test_set_selling_price_computes_final_total_and_profit(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")
    body = _create_quotation(api_client)

    priced = _price_quotation(api_client, body["quotation_number"], "100.00")

    assert priced["selling_price_per_kg"] == "100.00"
    assert priced["final_total"] == "7876.20"  # 100 * 39.381 * 2
    assert priced["profit_amount"] == "2625.36"  # 7876.20 - (2625.42 * 2)


def test_price_rejected_for_legacy_quotation(api_client: TestClient, db_session: Session) -> None:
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

    response = api_client.patch(
        "/api/v1/quotations/Q-2026-0001/price",
        json={"selling_price_per_kg": "10.00"},
        headers=HEADERS,
    )
    assert response.status_code == 422


def test_charged_before_pricing_is_rejected(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")
    body = _create_quotation(api_client)

    response = api_client.patch(
        f"/api/v1/quotations/{body['quotation_number']}/charged",
        json={},
        headers=HEADERS,
    )
    assert response.status_code == 422


def test_charged_after_pricing_records_actual_amount_and_difference(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")
    body = _create_quotation(api_client)
    _price_quotation(api_client, body["quotation_number"], "100.00")

    response = api_client.patch(
        f"/api/v1/quotations/{body['quotation_number']}/charged",
        json={"actual_amount_charged": "8000.00"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    charged = response.json()
    assert charged["actual_amount_charged"] == "8000.00"
    assert charged["amount_difference"] == "123.80"  # 8000.00 - 7876.20


def test_charged_without_amount_defaults_to_final_total(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")
    body = _create_quotation(api_client)
    priced = _price_quotation(api_client, body["quotation_number"], "100.00")

    response = api_client.patch(
        f"/api/v1/quotations/{body['quotation_number']}/charged",
        json={},
        headers=HEADERS,
    )
    assert response.status_code == 200
    charged = response.json()
    assert charged["actual_amount_charged"] == priced["final_total"]
    assert Decimal(charged["amount_difference"]) == 0


def test_search_and_get_quotation(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Stainless Steel", purchase_rate="220.00")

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
    _seed_material(api_client, db_session, name="Mild Steel")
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


def test_edit_quotation_before_pricing_recomputes_weight_and_cost(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")
    body = _create_quotation(api_client)
    quotation_number = body["quotation_number"]

    response = api_client.patch(
        f"/api/v1/quotations/{quotation_number}",
        json={"waste_percent": "0"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    edited = response.json()

    # Weight before waste is unaffected by waste%; with 0% waste, final
    # estimated weight equals weight before waste, so break-even cost per kg
    # collapses to exactly the material's purchase rate (60.00).
    assert edited["net_weight"] == WEIGHT_BEFORE_WASTE
    assert edited["waste_weight"] == "0.000"
    assert edited["effective_weight"] == WEIGHT_BEFORE_WASTE
    assert edited["subtotal"] == "60.00"
    assert Decimal(edited["final_total"]) == 0  # still unpriced
    assert edited["quotation_number"] == quotation_number  # edit in place, no renumbering


def test_edit_quotation_after_pricing_recomputes_final_total(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")
    body = _create_quotation(api_client)
    _price_quotation(api_client, body["quotation_number"], "100.00")

    response = api_client.patch(
        f"/api/v1/quotations/{body['quotation_number']}",
        json={"quantity": 3},
        headers=HEADERS,
    )
    assert response.status_code == 200
    edited = response.json()

    assert edited["final_total"] == "11814.30"  # 100 * 39.381 * 3
    assert edited["profit_amount"] == "3938.04"  # 11814.30 - (2625.42 * 3)


def test_edit_quotation_material_change_recomputes_rate_and_weight(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel", density="7.85", purchase_rate="60.00")
    _seed_material(api_client, db_session, name="Aluminium", density="2.70", purchase_rate="40.00")
    body = _create_quotation(api_client)

    response = api_client.patch(
        f"/api/v1/quotations/{body['quotation_number']}",
        json={"material_name": "Aluminium"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    edited = response.json()

    assert edited["material_name"] == "Aluminium"
    assert edited["material_rate"] == "40.00"
    assert edited["net_weight"] != body["net_weight"]


def test_duplicate_quotation_after_pricing_snapshots_commercial_fields(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")
    body = _create_quotation(api_client)
    priced = _price_quotation(api_client, body["quotation_number"], "100.00")

    response = api_client.post(
        f"/api/v1/quotations/{priced['quotation_number']}/duplicate", headers=HEADERS
    )
    assert response.status_code == 201
    duplicate = response.json()

    assert duplicate["quotation_number"] != priced["quotation_number"]
    assert duplicate["selling_price_per_kg"] == priced["selling_price_per_kg"]
    assert duplicate["final_total"] == priced["final_total"]
    assert duplicate["material_cost"] == priced["material_cost"]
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
