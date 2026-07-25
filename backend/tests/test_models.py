"""Model-level tests: relationships, cascades, and constraints."""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    Design,
    LaserChargeMethod,
    LaserCuttingRate,
    LaserCuttingRateHistory,
    Material,
    MaterialPriceHistory,
    Quotation,
    User,
    UserRole,
)


def _make_user(db_session: Session, phone_number: str = "+911234567890") -> User:
    user = User(name="Asha Verma", phone_number=phone_number, role=UserRole.EMPLOYEE)
    db_session.add(user)
    db_session.flush()
    return user


def _make_material(db_session: Session, updated_by: User) -> Material:
    material = Material(
        name="Mild Steel",
        density=7.85,
        purchase_rate=60.00,
        selling_rate=75.00,
        profit_margin=25.00,
        updated_by=updated_by,
    )
    db_session.add(material)
    db_session.flush()
    return material


def test_quotation_with_designs_totals_and_relationships(db_session: Session) -> None:
    employee = _make_user(db_session)
    material = _make_material(db_session, employee)

    quotation = Quotation(
        quotation_number="Q-2026-0001",
        customer_name="Acme Fabricators",
        employee=employee,
        laser_charge_method=LaserChargeMethod.FLAT_PER_JOB,
        laser_rate_value=100.00,
        laser_charge_total=100.00,
        final_total=735.63,
    )
    design_one = Design(
        material=material,
        uploaded_file_url="https://example.com/design1.dxf",
        thickness=3.0,
        length=1200.0,
        width=600.0,
        quantity=2,
        estimated_weight=8.475,
        material_rate=75.00,
        material_purchase_rate=60.00,
        material_cost=635.63,
    )
    quotation.designs.append(design_one)

    db_session.add(quotation)
    db_session.commit()

    fetched = db_session.get(Quotation, quotation.id)
    assert fetched is not None
    assert fetched.employee.phone_number == "+911234567890"
    assert len(fetched.designs) == 1
    assert fetched.designs[0].material.name == "Mild Steel"


def test_deleting_quotation_cascades_to_its_designs(db_session: Session) -> None:
    employee = _make_user(db_session)
    material = _make_material(db_session, employee)

    quotation = Quotation(
        quotation_number="Q-2026-0002",
        customer_name="Beta Works",
        employee=employee,
        laser_charge_method=LaserChargeMethod.PER_SHEET,
        laser_rate_value=50.00,
    )
    quotation.designs.append(
        Design(
            material=material,
            uploaded_file_url="https://example.com/design2.dxf",
            thickness=5.0,
            length=500.0,
            width=500.0,
            quantity=1,
        )
    )
    db_session.add(quotation)
    db_session.commit()
    quotation_id = quotation.id

    db_session.delete(quotation)
    db_session.commit()

    remaining_designs = db_session.query(Design).filter_by(quotation_id=quotation_id).all()
    assert remaining_designs == []


def test_material_name_must_be_unique(db_session: Session) -> None:
    employee = _make_user(db_session)
    _make_material(db_session, employee)

    duplicate = Material(
        name="Mild Steel",
        density=7.85,
        purchase_rate=61.00,
        selling_rate=76.00,
        profit_margin=25.00,
        updated_by=employee,
    )
    db_session.add(duplicate)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_material_price_history_records_a_snapshot(db_session: Session) -> None:
    employee = _make_user(db_session)
    material = _make_material(db_session, employee)

    history_entry = MaterialPriceHistory(
        material=material,
        purchase_rate=material.purchase_rate,
        selling_rate=material.selling_rate,
        profit_margin=material.profit_margin,
        changed_by=employee,
    )
    db_session.add(history_entry)
    db_session.commit()

    assert len(material.price_history) == 1
    assert material.price_history[0].changed_by.phone_number == employee.phone_number


def test_laser_cutting_rate_history_records_a_snapshot(db_session: Session) -> None:
    employee = _make_user(db_session)

    rate = LaserCuttingRate(
        charge_method=LaserChargeMethod.PER_KG,
        rate_value=20.00,
        updated_by=employee,
    )
    db_session.add(rate)
    db_session.flush()

    history_entry = LaserCuttingRateHistory(
        laser_cutting_rate=rate,
        rate_value=rate.rate_value,
        changed_by=employee,
    )
    db_session.add(history_entry)
    db_session.commit()

    assert len(rate.history) == 1
    assert rate.history[0].changed_by.phone_number == employee.phone_number


def test_laser_cutting_rate_charge_method_must_be_unique(db_session: Session) -> None:
    employee = _make_user(db_session)
    db_session.add(
        LaserCuttingRate(
            charge_method=LaserChargeMethod.FLAT_PER_JOB, rate_value=500.00, updated_by=employee
        )
    )
    db_session.commit()

    db_session.add(
        LaserCuttingRate(
            charge_method=LaserChargeMethod.FLAT_PER_JOB, rate_value=600.00, updated_by=employee
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
