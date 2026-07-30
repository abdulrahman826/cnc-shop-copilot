"""StorageClient tests -- specifically the missing-object detection in
download_object(), since Supabase Storage doesn't consistently use HTTP 404
for a missing object (it can respond 400 with the real status nested in the
JSON body instead). This was a real production bug: every Excel workbook
sync failed at the "does one already exist?" check because the very first
attempt (no workbook yet) hit exactly this shape and was misread as a hard
error rather than "not found yet"."""

import httpx
import pytest

from app.config.settings import Settings
from app.services.storage_client import StorageClient, StorageError


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql+psycopg://user:pass@localhost:5432/test",
        secret_key="test-secret-key",
        internal_api_key="test-api-key",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
        supabase_quotations_bucket="quotations",
    )


def test_download_object_returns_none_on_plain_404(settings: Settings, monkeypatch) -> None:
    def fake_get(url, headers, timeout):
        return httpx.Response(404, json={"message": "not found"})

    monkeypatch.setattr(httpx, "get", fake_get)
    client = StorageClient(settings=settings)
    assert client.download_object("workbook/quotations.xlsx") is None


def test_download_object_returns_none_on_supabase_400_not_found_body(
    settings: Settings, monkeypatch
) -> None:
    """The real shape hit in production: HTTP 400 with a nested "404"."""

    def fake_get(url, headers, timeout):
        return httpx.Response(
            400,
            json={
                "statusCode": "404",
                "error": "not_found",
                "message": "Object not found",
                "code": "NoSuchKey",
            },
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    client = StorageClient(settings=settings)
    assert client.download_object("workbook/quotations.xlsx") is None


def test_download_object_raises_on_genuine_400(settings: Settings, monkeypatch) -> None:
    def fake_get(url, headers, timeout):
        return httpx.Response(400, json={"error": "InvalidRequest", "message": "bad bucket"})

    monkeypatch.setattr(httpx, "get", fake_get)
    client = StorageClient(settings=settings)
    with pytest.raises(StorageError):
        client.download_object("workbook/quotations.xlsx")


def test_download_object_raises_on_500(settings: Settings, monkeypatch) -> None:
    def fake_get(url, headers, timeout):
        return httpx.Response(500, text="internal error")

    monkeypatch.setattr(httpx, "get", fake_get)
    client = StorageClient(settings=settings)
    with pytest.raises(StorageError):
        client.download_object("workbook/quotations.xlsx")


def test_download_object_returns_content_on_success(settings: Settings, monkeypatch) -> None:
    def fake_get(url, headers, timeout):
        return httpx.Response(200, content=b"fake-xlsx-bytes")

    monkeypatch.setattr(httpx, "get", fake_get)
    client = StorageClient(settings=settings)
    assert client.download_object("workbook/quotations.xlsx") == b"fake-xlsx-bytes"
