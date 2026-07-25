"""Repository-layer tests: CRUD roundtrips and entity-specific queries."""

from sqlalchemy.orm import Session

from app.db.models import Design, LaserChargeMethod, Material, Quotation, User, UserRole
from app.repositories import (
    DesignRepository,
    MaterialPriceHistoryRepository,
    MaterialRepository,
    QuotationRepository,
    UserRepository,
)


def test_user_repository_create_and_get_by_phone_number(db_session: Session) -> None:
    repo = UserRepository(db_session)
    created = repo.create(
        User(name="Rehan", phone_number="+919876543210", role=UserRole.ADMIN)
    )
    db_session.commit()

    assert repo.get(created.id) is not None
    found = repo.get_by_phone_number("+919876543210")
    assert found is not None
    assert found.role == UserRole.ADMIN


def test_material_repository_get_by_name_and_list_all(db_session: Session) -> None:
    user_repo = UserRepository(db_session)
    employee = user_repo.create(User(name="Priya", phone_number="+911111111111"))

    material_repo = MaterialRepository(db_session)
    material_repo.create(
        Material(
            name="Aluminium",
            density=2.70,
            purchase_rate=200.00,
            selling_rate=240.00,
            profit_margin=20.00,
            updated_by=employee,
        )
    )
    material_repo.create(
        Material(
            name="Stainless Steel",
            density=8.00,
            purchase_rate=180.00,
            selling_rate=220.00,
            profit_margin=22.22,
            updated_by=employee,
        )
    )
    db_session.commit()

    assert material_repo.get_by_name("Aluminium") is not None
    all_materials = material_repo.list_all()
    assert [m.name for m in all_materials] == ["Aluminium", "Stainless Steel"]


def test_material_price_history_repository_orders_by_most_recent(db_session: Session) -> None:
    user_repo = UserRepository(db_session)
    employee = user_repo.create(User(name="Dev", phone_number="+912222222222"))

    material_repo = MaterialRepository(db_session)
    material = material_repo.create(
        Material(
            name="Brass",
            density=8.50,
            purchase_rate=300.00,
            selling_rate=350.00,
            profit_margin=16.67,
            updated_by=employee,
        )
    )
    db_session.commit()

    from app.db.models.material_price_history import MaterialPriceHistory

    history_repo = MaterialPriceHistoryRepository(db_session)
    history_repo.create(
        MaterialPriceHistory(
            material_id=material.id,
            purchase_rate=290.00,
            selling_rate=340.00,
            profit_margin=17.24,
            changed_by_id=employee.id,
        )
    )
    history_repo.create(
        MaterialPriceHistory(
            material_id=material.id,
            purchase_rate=300.00,
            selling_rate=350.00,
            profit_margin=16.67,
            changed_by_id=employee.id,
        )
    )
    db_session.commit()

    entries = history_repo.list_for_material(material.id)
    assert len(entries) == 2
    assert entries[0].id > entries[1].id  # most recent first


def test_quotation_repository_search_by_customer_name_and_quotation_number(
    db_session: Session,
) -> None:
    user_repo = UserRepository(db_session)
    employee = user_repo.create(User(name="Meera", phone_number="+913333333333"))

    material_repo = MaterialRepository(db_session)
    material = material_repo.create(
        Material(
            name="Copper",
            density=8.96,
            purchase_rate=500.00,
            selling_rate=560.00,
            profit_margin=12.00,
            updated_by=employee,
        )
    )

    quotation_repo = QuotationRepository(db_session)
    design_repo = DesignRepository(db_session)

    quotation = quotation_repo.create(
        Quotation(
            quotation_number="Q-2026-0100",
            customer_name="Sharma Industries",
            employee=employee,
            laser_charge_method=LaserChargeMethod.FLAT_PER_DESIGN,
            laser_rate_value=75.00,
        )
    )
    design_repo.create(
        Design(
            quotation_id=quotation.id,
            material_id=material.id,
            uploaded_file_url="https://example.com/d.dxf",
            thickness=2.0,
            length=300.0,
            width=300.0,
            quantity=5,
        )
    )
    db_session.commit()

    by_customer = quotation_repo.search(customer_name="sharma")
    assert len(by_customer) == 1
    assert by_customer[0].quotation_number == "Q-2026-0100"

    by_number = quotation_repo.search(quotation_number="2026-0100")
    assert len(by_number) == 1

    assert quotation_repo.get_by_quotation_number("Q-2026-0100") is not None
    assert len(design_repo.list_for_quotation(quotation.id)) == 1
