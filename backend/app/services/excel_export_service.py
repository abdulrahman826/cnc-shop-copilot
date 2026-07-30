"""Persistent Excel workbook export (openpyxl).

One workbook, `workbook/quotations.xlsx`, stored in Supabase Storage since
Render's backend filesystem is wiped on every redeploy/restart -- "local"
persistence has to mean the cloud bucket, not local disk. Every quotation
gets exactly one row: a fresh `create_quotation_v2` appends it, a later
`EDIT` overwrites that same row in place (matched by `quotation_number` in
column A) rather than appending a duplicate.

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
_HEADER = [
    "Quotation Number",
    "Date",
    "Customer Name",
    "Phone",
    "Material",
    "Thickness (mm)",
    "Net Weight (kg)",
    "Waste %",
    "Effective Weight (kg)",
    "Material Rate",
    "Material Cost",
    "Laser Charges",
    "Other Charges",
    "Subtotal",
    "Profit Margin %",
    "Profit Amount",
    "Final Total",
    "Remarks",
    "PDF URL",
]


def _row_values(quotation: Quotation) -> list[object]:
    return [
        quotation.quotation_number,
        quotation.created_at.isoformat() if quotation.created_at else "",
        quotation.customer_name,
        quotation.customer_phone or "",
        quotation.material.name if quotation.material else "",
        _decimal_or_blank(quotation.thickness),
        _decimal_or_blank(quotation.net_weight),
        _decimal_or_blank(quotation.waste_percent),
        _decimal_or_blank(quotation.effective_weight),
        _decimal_or_blank(quotation.material_rate),
        _decimal_or_blank(quotation.material_cost),
        _decimal_or_blank(quotation.laser_charge_total),
        _decimal_or_blank(quotation.other_charges),
        _decimal_or_blank(quotation.subtotal),
        _decimal_or_blank(quotation.profit_margin),
        _decimal_or_blank(quotation.profit_amount),
        _decimal_or_blank(quotation.final_total),
        quotation.remarks or "",
        quotation.pdf_url or "",
    ]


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
                if sheet.cell(row=row_index, column=1).value == quotation.quotation_number:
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
