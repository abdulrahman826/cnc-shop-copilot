"""Auth dependency tests: API key and employee-phone-based role resolution."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import User, UserRole


def _make_employee(db_session: Session) -> User:
    user = User(name="Employee One", phone_number="+910000000001", role=UserRole.EMPLOYEE)
    db_session.add(user)
    db_session.commit()
    return user


def _make_admin(db_session: Session) -> User:
    user = User(name="Admin One", phone_number="+910000000002", role=UserRole.ADMIN)
    db_session.add(user)
    db_session.commit()
    return user


def test_missing_api_key_is_rejected(api_client: TestClient) -> None:
    api_client.headers.pop("X-API-Key")
    response = api_client.get("/api/v1/materials", headers={"X-Employee-Phone": "+910000000001"})
    assert response.status_code == 422  # missing required header


def test_wrong_api_key_is_rejected(api_client: TestClient) -> None:
    api_client.headers["X-API-Key"] = "wrong-key"
    response = api_client.get("/api/v1/materials", headers={"X-Employee-Phone": "+910000000001"})
    assert response.status_code == 401


def test_unknown_employee_phone_is_rejected(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/materials", headers={"X-Employee-Phone": "+919999999999"})
    assert response.status_code == 401


def test_known_employee_can_access_employee_endpoints(
    api_client: TestClient, db_session: Session
) -> None:
    _make_employee(db_session)
    response = api_client.get("/api/v1/materials", headers={"X-Employee-Phone": "+910000000001"})
    assert response.status_code == 200


def test_employee_cannot_access_admin_endpoints(
    api_client: TestClient, db_session: Session
) -> None:
    _make_employee(db_session)
    response = api_client.get(
        "/api/v1/admin/reports/monthly?year=2026&month=1",
        headers={"X-Employee-Phone": "+910000000001"},
    )
    assert response.status_code == 403


def test_admin_can_access_admin_endpoints(api_client: TestClient, db_session: Session) -> None:
    _make_admin(db_session)
    response = api_client.get(
        "/api/v1/admin/reports/monthly?year=2026&month=1",
        headers={"X-Employee-Phone": "+910000000002"},
    )
    assert response.status_code == 200
