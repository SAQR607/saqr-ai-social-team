"""Dispatch a cloud render to GitHub Actions (video-production workflow).

Rendering never runs on the owner's machine: this module only fires the
workflow with the full job payload (script + storyboard), and the workflow
rebuilds the manifest and renders on a runner. Missing token, missing repo
name or a network error are all *logged and skipped* - the job file is already
persisted, so a later dispatch (manual or retried task) still has everything.
"""

from __future__ import annotations

import os

import httpx

from ..config import config
from ..log import event, register_secret

API = "https://api.github.com"
EVENT_TYPE = "video-production"
WORKFLOW = "video-production.yml"


def render_payload(content_id: str, job: dict) -> dict:
    """Exact repository_dispatch body (pure - unit tested without network)."""
    return {
        "event_type": EVENT_TYPE,
        "client_payload": {"content_id": content_id, "job": job},
    }


def dispatch_render(content_id: str, job: dict, *, repo: str | None = None,
                    client: httpx.Client | None = None) -> dict:
    repo = repo if repo is not None else os.getenv("GITHUB_REPOSITORY", "")
    if not config.gh_pat:
        event("render.skipped", content_id=content_id, reason="no GH_DISPATCH_PAT")
        return {"dispatched": False, "reason": "no_token"}
    if not repo:
        event("render.skipped", content_id=content_id, reason="no GITHUB_REPOSITORY")
        return {"dispatched": False, "reason": "no_repo"}
    register_secret(config.gh_pat)
    http = client or httpx.Client(timeout=15.0)
    try:
        resp = http.post(
            f"{API}/repos/{repo}/dispatches",
            headers={
                "Authorization": f"Bearer {config.gh_pat}",
                "Accept": "application/vnd.github+json",
            },
            json=render_payload(content_id, job),
        )
    except httpx.HTTPError as exc:
        event("render.dispatch_failed", content_id=content_id, error=str(exc)[:200])
        return {"dispatched": False, "reason": "network"}
    if resp.status_code >= 400:
        event("render.dispatch_failed", content_id=content_id, status=resp.status_code)
        return {"dispatched": False, "reason": f"http_{resp.status_code}"}
    event("render.dispatched", content_id=content_id, workflow=WORKFLOW)
    return {"dispatched": True}


__all__ = ["dispatch_render", "render_payload", "EVENT_TYPE", "WORKFLOW"]
