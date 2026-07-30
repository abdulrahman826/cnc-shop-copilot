"""Persistent Excel workbook export (openpyxl).

One workbook, `workbook/quotations.xlsx`, stored in Supabase Storage since
Render's backend filesystem is wiped on every redeploy/restart -- "local"
persistence has to mean the cloud bucket, not local disk. Every quotation
gets exactly one row: a fresh `create_quotation_v2` appends it, a later
`PRICE`/`EDIT`/`CHARGED` overwrites that same row in place (matched by
`quotation_number` in column **2** -- Date & Time is column 1, see
`_HEADER`) rather than appending a duplicate.

Called best-effort from `QuotationService` -- a Supabase Storage outage
must never block quotation creation/editing, so failures are logged and
swallowed here, not raised.
"""

import logging
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from app.db.models.quotation import Quotation
from app.services.storage_client import StorageClient

logger = logging.getLogger(__name__)

_WORKBOOK_PATH = "workbook/quotations.xlsx"
_SHEET_NAME = "Quotations"
# Quotation Number is column 2 (Date & Time is column 1) -- the existing-row
# scan in append_or_update_quotation_row must match this, not column 1.
_QUOTATION_NUMBER_COLUMN = 2
_HEADER = [
    "Date & Time",
    "Quotation Number",
    "Customer Name",
    "Material",
    "Length",
    "Width",
    "Thickness (mm)",
    "Material Density (g/cm3)",
    "Calculated Area (m2)",
    "Calculated Volume (m3)",
    "Estimated Weight Before Waste (kg)",
    "Waste Percentage",
    "Waste Weight (kg)",
    "Final Estimated Weight (kg)",
    "Original Sheet Weight (if entered)",
    "Material Purchase Price Per Kg",
    "Original Sheet Cost",
    "Break-even Cost Per Kg",
    "Selling Price Per Kg",
    "Quantity",
    "Final Quotation Amount",
    "Actual Amount Charged",
    "Difference (Profit/Discount)",
    "Employee Name",
    "Design Photo Path",
    "Remarks",
]


def _row_values(quotation: Quotation) -> list[object]:
    return [
        quotation.created_at.isoformat() if quotation.created_at else "",
        quotation.quotation_number,
        quotation.customer_name,
        quotation.material.name if quotation.material else "",
        _length_or_blank(quotation.length_value, quotation.length_unit),
        _length_or_blank(quotation.width_value, quotation.width_unit),
        _decimal_or_blank(quotation.thickness),
        _decimal_or_blank(quotation.material.density) if quotation.material else "",
        _decimal_or_blank(quotation.area_m2),
        _decimal_or_blank(quotation.volume_m3),
        _decimal_or_blank(quotation.net_weight),
        _decimal_or_blank(quotation.waste_percent),
        _decimal_or_blank(quotation.waste_weight),
        _decimal_or_blank(quotation.effective_weight),
        _decimal_or_blank(quotation.original_sheet_weight_manual),
        _decimal_or_blank(quotation.material_rate),
        _decimal_or_blank(quotation.material_cost),
        _decimal_or_blank(quotation.subtotal),
        _decimal_or_blank(quotation.selling_price_per_kg),
        quotation.quantity if quotation.quantity is not None else "",
        _decimal_or_blank(quotation.final_total),
        _decimal_or_blank(quotation.actual_amount_charged),
        _decimal_or_blank(quotation.amount_difference),
        quotation.employee_name or "",
        quotation.image_url or quotation.design_file_url or "",
        quotation.remarks or "",
    ]


def _length_or_blank(value: Decimal | float | None, unit: str | None) -> object:
    if value is None:
        return ""
    return f"{value} {unit}" if unit else str(value)


def _decimal_or_blank(value: Decimal | float | None) -> object:
    return float(value) if value is not None else ""


class ExcelExportService:
    def __init__(self, storage: StorageClient | None = None) -> None:
        self.storage = storage or StorageClient()

    def _load_or_create_workbook(self) -> tuple[Workbook, Worksheet]:
        existing = self.storage.download_object(_WORKBOOK_PATH)
        if existing is not None:
            workbook = load_workbook(BytesIO(existing))
            sheet = workbook[_SHEET_NAME]
        else:
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = _SHEET_NAME
            sheet.append(_HEADER)
        return workbook, sheet

    def append_or_update_quotation_row(self, quotation: Quotation) -> None:
        """Best-effort: logs and returns on any failure, never raises."""
        try:
            workbook, sheet = self._load_or_create_workbook()
            row_values = _row_values(quotation)

            existing_row_index = None
            for row_index in range(2, sheet.max_row + 1):
                cell = sheet.cell(row=row_index, column=_QUOTATION_NUMBER_COLUMN)
                if cell.value == quotation.quotation_number:
                    existing_row_index = row_index
                    break

            if existing_row_index is not None:
                for column_index, value in enumerate(row_values, start=1):
                    sheet.cell(row=existing_row_index, column=column_index, value=value)
            else:
                sheet.append(row_values)

            buffer = BytesIO()
            workbook.save(buffer)
            self.storage.upload_object(
                _WORKBOOK_PATH,
                buffer.getvalue(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            quotation.excel_synced_at = datetime.now(UTC)
        except Exception:
            logger.warning(
                "Failed to sync quotation %s to the Excel workbook", quotation.quotation_number,
                exc_info=True,
            )
