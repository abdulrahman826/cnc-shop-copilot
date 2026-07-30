"""Quotation PDF generation (ReportLab).

Branches on `pricing_model`: `flat_v2` renders the single flat line-item
layout the redesigned WhatsApp flow produces; `legacy_v1` renders the
older multi-design layout, so "reprint PDF" under History keeps working
for the 3 pre-existing production quotations too. No AI/OCR involved --
every value rendered here already lives on the `Quotation`/`Design` rows,
computed deterministically by the service layer.

The generated PDF always uploads to a fixed path,
`Quotations/{quotation_number}/quotation.pdf`, so a previously-shared link
keeps working after an `EDIT` regenerates the document.
"""

import logging
from decimal import Decimal
from io import BytesIO

import httpx
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.db.models.quotation import Quotation
from app.services.storage_client import StorageClient

logger = logging.getLogger(__name__)

_COMPANY_NAME = "CNC Shop Copilot"
_TABLE_STYLE = TableStyle(
    [
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
)


def _money(value: Decimal | float | None) -> str:
    return f"{Decimal(value):.2f}" if value is not None else "-"


def _thumbnail(image_url: str) -> Image | None:
    try:
        response = httpx.get(image_url, timeout=15)
        response.raise_for_status()
        return Image(BytesIO(response.content), width=60 * mm, height=60 * mm, kind="proportional")
    except Exception:
        logger.warning("Could not fetch design image thumbnail from %s", image_url, exc_info=True)
        return None


def _length(value: Decimal | float | None, unit: str | None) -> str:
    if value is None:
        return "-"
    return f"{value} {unit}" if unit else str(value)


def _build_flat_v2_story(quotation: Quotation, styles) -> list:
    story = [
        Paragraph(_COMPANY_NAME, styles["Title"]),
        Paragraph(f"Quotation {quotation.quotation_number}", styles["Heading2"]),
        Paragraph(f"Date: {quotation.created_at:%d-%m-%Y}", styles["Normal"]),
        Spacer(1, 6 * mm),
        Table(
            [
                ["Customer", quotation.customer_name],
                ["Phone", quotation.customer_phone or "-"],
                ["Material", quotation.material.name if quotation.material else "-"],
                ["Length", _length(quotation.length_value, quotation.length_unit)],
                ["Width", _length(quotation.width_value, quotation.width_unit)],
                ["Thickness (mm)", _money(quotation.thickness)],
                [
                    "Material Density (g/cm3)",
                    _money(quotation.material.density) if quotation.material else "-",
                ],
                ["Calculated Area (m2)", _money(quotation.area_m2)],
                ["Calculated Volume (m3)", _money(quotation.volume_m3)],
                ["Estimated Weight Before Waste (kg)", _money(quotation.net_weight)],
                ["Waste %", _money(quotation.waste_percent)],
                ["Waste Weight (kg)", _money(quotation.waste_weight)],
                ["Final Estimated Weight (kg)", _money(quotation.effective_weight)],
                ["Original Sheet Cost", _money(quotation.material_cost)],
                ["Break-even Cost Per Kg", _money(quotation.subtotal)],
                ["Selling Price Per Kg", _money(quotation.selling_price_per_kg)],
                ["Quantity", str(quotation.quantity) if quotation.quantity is not None else "-"],
                ["Grand Total", _money(quotation.final_total)],
            ],
            colWidths=[65 * mm, 90 * mm],
            style=_TABLE_STYLE,
        ),
        Spacer(1, 6 * mm),
        Paragraph(f"Remarks: {quotation.remarks or '-'}", styles["Normal"]),
    ]
    if quotation.image_url:
        thumbnail = _thumbnail(quotation.image_url)
        if thumbnail is not None:
            story.append(Spacer(1, 6 * mm))
            story.append(thumbnail)
    return story


def _build_legacy_v1_story(quotation: Quotation, styles) -> list:
    rows = [["Material", "Thickness", "Length", "Width", "Qty", "Weight (kg)", "Cost"]]
    for design in quotation.designs:
        rows.append(
            [
                design.material.name if design.material else "-",
                _money(design.thickness),
                _money(design.length),
                _money(design.width),
                str(design.quantity),
                _money(design.estimated_weight),
                _money(design.material_cost),
            ]
        )

    return [
        Paragraph(_COMPANY_NAME, styles["Title"]),
        Paragraph(f"Quotation {quotation.quotation_number}", styles["Heading2"]),
        Paragraph(f"Date: {quotation.created_at:%d-%m-%Y}", styles["Normal"]),
        Spacer(1, 6 * mm),
        Paragraph(f"Customer: {quotation.customer_name}", styles["Normal"]),
        Spacer(1, 6 * mm),
        Table(rows, style=_TABLE_STYLE),
        Spacer(1, 6 * mm),
        Table(
            [
                ["Laser Charges", _money(quotation.laser_charge_total)],
                ["Grand Total", _money(quotation.final_total)],
            ],
            colWidths=[55 * mm, 100 * mm],
            style=_TABLE_STYLE,
        ),
    ]


class PdfService:
    def __init__(self, storage: StorageClient | None = None) -> None:
        self.storage = storage or StorageClient()

    def generate(self, quotation: Quotation) -> str:
        styles = getSampleStyleSheet()
        buffer = BytesIO()
        document = SimpleDocTemplate(buffer, pagesize=A4)

        if quotation.pricing_model == "flat_v2":
            story = _build_flat_v2_story(quotation, styles)
        else:
            story = _build_legacy_v1_story(quotation, styles)

        document.build(story)

        pdf_url = self.storage.upload_object(
            f"Quotations/{quotation.quotation_number}/quotation.pdf",
            buffer.getvalue(),
            content_type="application/pdf",
        )
        quotation.pdf_url = pdf_url
        return pdf_url
