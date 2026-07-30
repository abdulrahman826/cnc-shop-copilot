"""Excel export service tests, against a fake in-memory StorageClient
(no real Supabase Storage involved) -- exercises append-vs-update-in-place
behavior and the best-effort (never-raises) failure contract.

Quotation Number lives in column 2 (Date & Time is column 1) under the
26-column dimension-based header -- the existing-row scan in
append_or_update_quotation_row must match that, not column 1, or every
PRICE/EDIT/CHARGED update would silently duplicate a row instead of
overwriting it in place. test_editing_existing_quotation_overwrites_row_in_place
is the regression test for exactly that bug class.
"""

from datetime import datetime
from decimal import Decimal

from openpyxl import load_workbook

from app.db.models.quotation import Quotation
from app.services.excel_export_service import ExcelExportService

_QUOTATION_NUMBER_COLUMN = 2
_FINAL_TOTAL_COLUMN = 21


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
        final_total=Decimal("7876.20"),
        actual_amount_charged=None,
        amount_difference=None,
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
    assert sheet.cell(row=1, column=_QUOTATION_NUMBER_COLUMN).value == "Quotation Number"
    assert sheet.cell(row=2, column=_QUOTATION_NUMBER_COLUMN).value == "Q0001"
    assert sheet.cell(row=2, column=_FINAL_TOTAL_COLUMN).value == 7876.20


def test_second_quotation_appends_new_row() -> None:
    storage = _FakeStorageClient()
    service = ExcelExportService(storage=storage)

    service.append_or_update_quotation_row(_quotation("Q0001"))
    service.append_or_update_quotation_row(_quotation("Q0002", customer_name="Beta Works"))

    sheet = load_workbook_from_storage(storage)["Quotations"]
    assert sheet.max_row == 3  # header + 2 rows
    assert sheet.cell(row=3, column=_QUOTATION_NUMBER_COLUMN).value == "Q0002"


def test_editing_existing_quotation_overwrites_row_in_place() -> None:
    """Regression test: Quotation Number is column 2, not column 1, under the
    26-column header -- if the existing-row scan ever regresses to column 1
    (which holds Date & Time), this would append a duplicate row instead."""
    storage = _FakeStorageClient()
    service = ExcelExportService(storage=storage)

    service.append_or_update_quotation_row(_quotation("Q0001"))
    service.append_or_update_quotation_row(
        _quotation("Q0001", final_total=Decimal("9000.00"))
    )

    sheet = load_workbook_from_storage(storage)["Quotations"]
    assert sheet.max_row == 2  # header + 1 row, never duplicated
    assert sheet.cell(row=2, column=_FINAL_TOTAL_COLUMN).value == 9000.00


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
