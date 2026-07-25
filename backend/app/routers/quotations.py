"""Quotation endpoints: creation and job-history search.

Employee-facing (any authenticated employee). Creating a quotation triggers
the entire weight/cost calculation pipeline in QuotationService -- this
router does nothing but validate the request shape and delegate.
"""

from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.models.user import User
from app.dependencies import get_current_user, get_db
from app.schemas.quotation import QuotationCreate, QuotationRead, QuotationSearchParams
from app.services.quotation_service import QuotationService

router = APIRouter(
    prefix="/quotations", tags=["quotations"], dependencies=[Depends(get_current_user)]
)


@router.post("", response_model=QuotationRead, status_code=status.HTTP_201_CREATED)
def create_quotation(
    payload: QuotationCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> QuotationRead:
    return QuotationService(db).create_quotation(payload, actor)


@router.get("", response_model=list[QuotationRead])
def search_quotations(
    db: Session = Depends(get_db),
    customer_name: str | None = Query(default=None),
    quotation_number: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> list[QuotationRead]:
    params = QuotationSearchParams(
        customer_name=customer_name,
        quotation_number=quotation_number,
        date_from=date_from,
        date_to=date_to,
    )
    return QuotationService(db).search(params)


@router.get("/{quotation_number}", response_model=QuotationRead)
def get_quotation(quotation_number: str, db: Session = Depends(get_db)) -> QuotationRead:
    return QuotationService(db).get_by_number(quotation_number)
