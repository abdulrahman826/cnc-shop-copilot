"""PDF generation tests, against a fake in-memory StorageClient (no real
Supabase Storage involved) -- exercises both pricing_model branches."""

from datetime import datetime
from decimal import Decimal

from app.db.models.design import Design
from app.db.models.laser_cutting_rate import LaserChargeMethod
from app.db.models.material import Material
from app.db.models.quotation import Quotation
from app.services.pdf_service import PdfService


class _FakeStorageClient:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def download_object(self, path: str) -> bytes | None:
        return self.objects.get(path)

    def upload_object(self, path: str, content: bytes, content_type: str) -> str:
        self.objects[path] = content
        return f"https://fake.storage/{path}"


def _flat_v2_quotation() -> Quotation:
    material = Material(
        name="Mild Steel",
        density=Decimal("7.85"),
        purchase_rate=Decimal("50.00"),
        selling_rate=Decimal("60.00"),
        profit_margin=Decimal("20.00"),
        updated_by_id=1,
    )
    return Quotation(
        quotation_number="Q0001",
        pricing_model="flat_v2",
        customer_name="Acme Fabricators",
        customer_phone="9876543210",
        created_at=datetime(2026, 7, 1, 12, 0, 0),
        material=material,
        length_value=Decimal("5"),
        length_unit="feet",
        width_value=Decimal("4"),
        width_unit="feet",
        thickness=Decimal("3"),
        area_m2=Decimal("1.858061"),
        volume_m3=Decimal("0.005574183"),
        net_weight=Decimal("43.757"),
        waste_percent=Decimal("10"),
        waste_weight=Decimal("4.376"),
        effective_weight=Decimal("39.381"),
        material_rate=Decimal("60.00"),
        material_cost=Decimal("2625.42"),
        subtotal=Decimal("66.67"),
        selling_price_per_kg=Decimal("100.00"),
        quantity=2,
        profit_margin=Decimal("20.00"),
        profit_amount=Decimal("2625.36"),
        final_total=Decimal("7876.20"),
        remarks="urgent job",
    )


def _legacy_v1_quotation() -> Quotation:
    material = Material(
        name="Aluminium",
        density=Decimal("2.70"),
        purchase_rate=Decimal("200.00"),
        selling_rate=Decimal("240.00"),
        profit_margin=Decimal("20.00"),
        updated_by_id=1,
    )
    quotation = Quotation(
        quotation_number="Q-2026-0001",
        pricing_model="legacy_v1",
        customer_name="Legacy Customer",
        created_at=datetime(2026, 6, 1, 12, 0, 0),
        laser_charge_method=LaserChargeMethod.FLAT_PER_JOB,
        laser_rate_value=Decimal("500.00"),
        laser_charge_total=Decimal("500.00"),
        final_total=Decimal("1383.13"),
    )
    quotation.designs.append(
        Design(
            material=material,
            uploaded_file_url="https://example.com/d1.dxf",
            thickness=Decimal("3"),
            length=Decimal("1000"),
            width=Decimal("500"),
            quantity=2,
            estimated_weight=Decimal("11.775"),
            material_rate=Decimal("240.00"),
            material_purchase_rate=Decimal("200.00"),
            material_cost=Decimal("883.13"),
        )
    )
    return quotation


def test_generate_flat_v2_pdf_uploads_to_quotation_folder() -> None:
    storage = _FakeStorageClient()
    service = PdfService(storage=storage)
    quotation = _flat_v2_quotation()

    pdf_url = service.generate(quotation)

    assert "Quotations/Q0001/quotation.pdf" in pdf_url
    assert "Quotations/Q0001/quotation.pdf" in storage.objects
    assert storage.objects["Quotations/Q0001/quotation.pdf"][:4] == b"%PDF"
    assert quotation.pdf_url == pdf_url


def test_generate_legacy_v1_pdf_renders_designs_layout() -> None:
    storage = _FakeStorageClient()
    service = PdfService(storage=storage)
    quotation = _legacy_v1_quotation()

    pdf_url = service.generate(quotation)

    assert "Quotations/Q-2026-0001/quotation.pdf" in pdf_url
    assert storage.objects["Quotations/Q-2026-0001/quotation.pdf"][:4] == b"%PDF"


def test_regenerating_pdf_overwrites_same_fixed_path() -> None:
    storage = _FakeStorageClient()
    service = PdfService(storage=storage)
    quotation = _flat_v2_quotation()

    first_url = service.generate(quotation)
    quotation.final_total = Decimal("9999.99")
    second_url = service.generate(quotation)

    assert first_url == second_url
    assert len(storage.objects) == 1
