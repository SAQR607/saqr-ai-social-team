"""Thin Meta Graph API client (official endpoints only, no third-party SDK).

Tokens never leave the request they belong to and are never logged: the shared
logger masks anything registered as a secret.
"""

from __future__ import annotations

from typing import Any

import httpx

from ..config import config
from ..log import event, register_secret

GRAPH = "https://graph.facebook.com"


class GraphError(RuntimeError):
    """Meta refused the call. The caller decides retry vs. park the task."""


class GraphClient:
    def __init__(self, token: str, *, client: httpx.Client | None = None,
                 version: str | None = None) -> None:
        if not token:
            raise GraphError("missing access token - set the Meta secrets (see docs/META_SETUP.md)")
        self.token = token
        register_secret(token)
        self.version = (version or config.meta_api_version).lstrip("/")
        self._http = client or httpx.Client(timeout=45.0)

    def _url(self, path: str) -> str:
        path = path.lstrip("/")
        return f"{GRAPH}/{path}" if path.startswith((self.version, "debug_token")) \
            else f"{GRAPH}/{self.version}/{path}"

    def get(self, path: str, **params: Any) -> dict[str, Any]:
        return self._request("GET", path, params=params)

    def post(self, path: str, **data: Any) -> dict[str, Any]:
        return self._request("POST", path, data=data)

    def _request(self, method: str, path: str, *, params: dict[str, Any] | None = None,
                 data: dict[str, Any] | None = None) -> dict[str, Any]:
        params = {k: v for k, v in (params or {}).items() if v is not None}
        params.setdefault("access_token", self.token)
        data = {k: v for k, v in (data or {}).items() if v is not None} or None
        try:
            resp = self._http.request(method, self._url(path), params=params, data=data)
        except httpx.HTTPError as exc:
            raise GraphError(f"network error calling Meta: {exc}") from exc
        try:
            payload = resp.json()
        except ValueError:
            payload = {"error": {"message": resp.text[:300]}}
        if resp.status_code >= 400 or "error" in payload:
            error = payload.get("error") or {}
            code = error.get("code", resp.status_code)
            event("meta.error", path=path, code=code)
            raise GraphError(f"Meta {code} on {path}: {str(error.get('message'))[:300]}")
        event("meta.ok", path=path, status=resp.status_code)
        return payload


def fb_page_token(*, client: httpx.Client | None = None) -> str:
    """Page token for Facebook: publishing and insights require a Page token
    (Meta #190), but the stored secret may be a user token. Exchange it through
    /me/accounts; on any problem fall back to the stored value unchanged -
    verify_production probes this exchange explicitly and reports which one
    is in use, so a silent fallback can never fake a green run."""
    token = config.fb_page_token
    if not token:
        return token
    try:
        pages = GraphClient(token, client=client).get("me/accounts").get("data") or []
    except GraphError as exc:
        event("page_token.fallback", reason=str(exc)[:200])
        return token
    for page in pages:
        if str(page.get("id")) == str(config.fb_page_id) and page.get("access_token"):
            return str(page["access_token"])
    event("page_token.fallback", reason="no matching Page entry in /me/accounts")
    return token


def page_client() -> GraphClient:
    return GraphClient(fb_page_token())


def instagram_client() -> GraphClient:
    return GraphClient(config.ig_token)
