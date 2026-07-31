"""Quotation endpoints: flat-formula creation, editing, files, PDF, job history.

Employee-facing (any authenticated employee). Creating/editing a quotation
triggers the entire formula pipeline in QuotationService -- this router
does nothing but validate the request shape and delegate.
"""

from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.models.user import User
from app.dependencies import get_current_user, get_db
from app.schemas.quotation import (
    QuotationChargedUpdate,
    QuotationCreateFlat,
    QuotationEstimateRequest,
    QuotationEstimateResponse,
    QuotationFileAttach,
    QuotationRead,
    QuotationSearchParams,
    QuotationSetPrice,
    QuotationUpdate,
)
from app.services.quotation_service import QuotationService

router = APIRouter(
    prefix="/quotations", tags=["quotations"], dependencies=[Depends(get_current_user)]
)


@router.post("", response_model=QuotationRead, status_code=status.HTTP_201_CREATED)
def create_quotation(
    payload: QuotationCreateFlat,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> QuotationRead:
    return QuotationService(db).create_quotation_v2(payload, actor)


@router.post("/estimate", response_model=QuotationEstimateResponse)
def estimate_quotation(
    payload: QuotationEstimateRequest,
    db: Session = Depends(get_db),
) -> QuotationEstimateResponse:
    return QuotationService(db).estimate(payload)


@router.get("", response_model=list[QuotationRead])
def search_quotations(
    db: Session = Depends(get_db),
    customer_name: str | None = Query(default=None),
    customer_phone: str | None = Query(default=None),
    quotation_number: str | None = Query(default=None),
    material_name: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> list[QuotationRead]:
    params = QuotationSearchParams(
        customer_name=customer_name,
        customer_phone=customer_phone,
        quotation_number=quotation_number,
        material_name=material_name,
        date_from=date_from,
        date_to=date_to,
    )
    return QuotationService(db).search(params)


@router.get("/{quotation_number}", response_model=QuotationRead)
def get_quotation(quotation_number: str, db: Session = Depends(get_db)) -> QuotationRead:
    return QuotationService(db).get_by_number(quotation_number)


@router.patch("/{quotation_number}", response_model=QuotationRead)
def edit_quotation(
    quotation_number: str,
    payload: QuotationUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> QuotationRead:
    return QuotationService(db).update_quotation(quotation_number, payload, actor)


@router.patch("/{quotation_number}/price", response_model=QuotationRead)
def set_quotation_price(
    quotation_number: str,
    payload: QuotationSetPrice,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> QuotationRead:
    return QuotationService(db).set_selling_price(quotation_number, payload, actor)


@router.patch("/{quotation_number}/charged", response_model=QuotationRead)
def record_quotation_charged_amount(
    quotation_number: str,
    payload: QuotationChargedUpdate,
    db: Session = Depends(get_db),
) -> QuotationRead:
    return QuotationService(db).record_actual_amount(quotation_number, payload)


@router.patch("/{quotation_number}/files", response_model=QuotationRead)
def attach_quotation_files(
    quotation_number: str,
    payload: QuotationFileAttach,
    db: Session = Depends(get_db),
) -> QuotationRead:
    return QuotationService(db).attach_files(quotation_number, payload)


@router.post(
    "/{quotation_number}/duplicate",
    response_model=QuotationRead,
    status_code=status.HTTP_201_CREATED,
)
def duplicate_quotation(
    quotation_number: str,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> QuotationRead:
    return QuotationService(db).duplicate_quotation(quotation_number, actor)


@router.post("/{quotation_number}/pdf", response_model=QuotationRead)
def generate_quotation_pdf(quotation_number: str, db: Session = Depends(get_db)) -> QuotationRead:
    service = QuotationService(db)
    quotation = service.get_by_number(quotation_number)
    service.pdf.generate(quotation)
    db.commit()
    db.refresh(quotation)
    return quotation
