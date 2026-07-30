"""Excel export service tests, against a fake in-memory StorageClient
(no real Supabase Storage involved) -- exercises append-vs-update-in-place
behavior and the best-effort (never-raises) failure contract."""

from datetime import datetime
from decimal import Decimal

from openpyxl import load_workbook

from app.db.models.quotation import Quotation
from app.services.excel_export_service import ExcelExportService


class _FakeStorageClient:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def download_object(self, path: str) -> bytes | None:
        return self.objects.get(path)

    def upload_object(self, path: str, content: bytes, content_type: str) -> str:
        self.objects[path] = content
        return f"https://fake.storage/{path}"


class _RaisingStorageClient:
    def download_object(self, path: str) -> bytes | None:
        raise RuntimeError("Supabase Storage is down")

    def upload_object(self, path: str, content: bytes, content_type: str) -> str:
        raise RuntimeError("Supabase Storage is down")


def _quotation(quotation_number: str, **overrides) -> Quotation:
    defaults = dict(
        quotation_number=quotation_number,
        pricing_model="flat_v2",
        customer_name="Acme Fabricators",
        customer_phone="9876543210",
        created_at=datetime(2026, 7, 1, 12, 0, 0),
        thickness=Decimal("5"),
        net_weight=Decimal("10"),
        waste_percent=Decimal("10"),
        effective_weight=Decimal("11.000"),
        material_rate=Decimal("60.00"),
        material_cost=Decimal("660.00"),
        laser_charge_total=Decimal("500.00"),
        other_charges=Decimal("100.00"),
        subtotal=Decimal("1260.00"),
        profit_margin=Decimal("20.00"),
        profit_amount=Decimal("252.00"),
        final_total=Decimal("1512.00"),
        remarks="urgent",
    )
    defaults.update(overrides)
    return Quotation(**defaults)


def test_append_creates_workbook_with_header_and_row() -> None:
    storage = _FakeStorageClient()
    service = ExcelExportService(storage=storage)

    service.append_or_update_quotation_row(_quotation("Q0001"))

    workbook = load_workbook_from_storage(storage)
    sheet = workbook["Quotations"]
    assert sheet.cell(row=1, column=1).value == "Quotation Number"
    assert sheet.cell(row=2, column=1).value == "Q0001"
    assert sheet.cell(row=2, column=17).value == 1512.00  # Final Total column


def test_second_quotation_appends_new_row() -> None:
    storage = _FakeStorageClient()
    service = ExcelExportService(storage=storage)

    service.append_or_update_quotation_row(_quotation("Q0001"))
    service.append_or_update_quotation_row(_quotation("Q0002", customer_name="Beta Works"))

    sheet = load_workbook_from_storage(storage)["Quotations"]
    assert sheet.max_row == 3  # header + 2 rows
    assert sheet.cell(row=3, column=1).value == "Q0002"


def test_editing_existing_quotation_overwrites_row_in_place() -> None:
    storage = _FakeStorageClient()
    service = ExcelExportService(storage=storage)

    service.append_or_update_quotation_row(_quotation("Q0001"))
    service.append_or_update_quotation_row(
        _quotation("Q0001", final_total=Decimal("2000.00"))
    )

    sheet = load_workbook_from_storage(storage)["Quotations"]
    assert sheet.max_row == 2  # header + 1 row, never duplicated
    assert sheet.cell(row=2, column=17).value == 2000.00


def test_storage_failure_is_swallowed_not_raised() -> None:
    service = ExcelExportService(storage=_RaisingStorageClient())
    quotation = _quotation("Q0001")

    service.append_or_update_quotation_row(quotation)  # must not raise

    assert quotation.excel_synced_at is None


def test_successful_sync_sets_excel_synced_at() -> None:
    service = ExcelExportService(storage=_FakeStorageClient())
    quotation = _quotation("Q0001")

    service.append_or_update_quotation_row(quotation)

    assert quotation.excel_synced_at is not None


def load_workbook_from_storage(storage: _FakeStorageClient):
    from io import BytesIO

    return load_workbook(BytesIO(storage.objects["workbook/quotations.xlsx"]))
