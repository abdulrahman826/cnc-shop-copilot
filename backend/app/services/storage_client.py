"""Thin Supabase Storage REST client.

Plain HTTP against Supabase's Storage API (no `supabase-py` SDK -- matches
the same plain-HTTP approach n8n already uses for its own Supabase Storage
calls), used only for the system-generated artifacts this backend now
produces directly: the persistent Excel workbook and generated PDFs.
Employee-uploaded design files/images still go through n8n exactly as
before -- this client is not involved in that path.

Supabase's Storage API requires both `Authorization: Bearer <key>` and a
separate `apikey: <key>` header carrying the same secret (a known Supabase
quirk already hit and worked around in the n8n workflow).
"""

import httpx

from app.config.settings import Settings, get_settings


class StorageError(Exception):
    """Raised when Supabase Storage returns an unexpected error response."""


class StorageClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._settings.supabase_service_role_key}",
            "apikey": self._settings.supabase_service_role_key,
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _object_url(self, path: str) -> str:
        bucket = self._settings.supabase_quotations_bucket
        return f"{self._settings.supabase_url}/storage/v1/object/{bucket}/{path}"

    def public_url(self, path: str) -> str:
        bucket = self._settings.supabase_quotations_bucket
        return f"{self._settings.supabase_url}/storage/v1/object/public/{bucket}/{path}"

    def upload_object(self, path: str, content: bytes, content_type: str) -> str:
        """Upload (upsert) `content` to `path`, returning its public URL."""
        headers = self._headers(content_type)
        headers["x-upsert"] = "true"
        response = httpx.post(self._object_url(path), headers=headers, content=content, timeout=30)
        if response.status_code >= 400:
            raise StorageError(
                f"Supabase Storage upload to '{path}' failed: "
                f"{response.status_code} {response.text}"
            )
        return self.public_url(path)

    def download_object(self, path: str) -> bytes | None:
        """Download `path`, or return None if it doesn't exist yet.

        Supabase Storage doesn't consistently use HTTP 404 for a missing
        object -- it can respond 400 with a JSON body like
        `{"statusCode": "404", "error": "not_found", "code": "NoSuchKey"}`,
        the real status embedded in the body rather than the transport
        status. Both shapes mean "not found yet" here, not an error --
        without this, the very first workbook creation always failed at
        this "does one already exist?" check.
        """
        response = httpx.get(self._object_url(path), headers=self._headers(), timeout=30)
        if response.status_code == 404:
            return None
        if response.status_code == 400:
            try:
                body = response.json()
            except ValueError:
                body = {}
            if body.get("error") == "not_found" or body.get("code") == "NoSuchKey":
                return None
        if response.status_code >= 400:
            raise StorageError(
                f"Supabase Storage download of '{path}' failed: "
                f"{response.status_code} {response.text}"
            )
        return response.content
