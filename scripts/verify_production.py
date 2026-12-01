"""Production verification - every integration, with real evidence, no secrets printed.

Run by .github/workflows/production-verify.yml (workflow_dispatch) where the
GitHub Secrets/Variables are already available as environment variables.

Checks: environment presence -> Telegram auth/webhook/one test message ->
Groq + Cloudflare real completions -> persistent database round-trip through a
SECOND connection -> Meta read-only verification -> media delivery.

Exit code 0 only when nothing FAILED/BLOCKED. Secrets are never printed:
every string that reaches the report passes through redact().
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

from saqr_team.config import config, load_dotenv  # noqa: E402
from saqr_team.log import setup  # noqa: E402

REPORT: list[dict[str, str]] = []
SECRETS: list[str] = []


def redact(text: str) -> str:
    out = str(text)
    for secret in SECRETS:
        if secret and len(secret) >= 6:
            out = out.replace(secret, "***")
    return out


def record(component: str, status: str, evidence: str) -> None:
    REPORT.append({"component": component, "status": status,
                   "evidence": redact(evidence)[:600]})
    print(f"[{status}] {component}: {redact(evidence)[:600]}", flush=True)


def _secrets_from_env() -> None:
    for name in ("TELEGRAM_BOT_TOKEN", "DB_AUTH_TOKEN", "LLM_GROQ_API_KEY",
                 "LLM_CLOUDFLARE_API_TOKEN", "FB_PAGE_ACCESS_TOKEN", "IG_ACCESS_TOKEN",
                 "META_APP_SECRET", "GH_DISPATCH_PAT", "TELEGRAM_WEBHOOK_SECRET"):
        value = os.getenv(name, "")
        if value:
            SECRETS.append(value)


# --------------------------------------------------------------------------- #
def check_env() -> None:
    required = {
        "LLM_PROVIDERS": os.getenv("LLM_PROVIDERS", ""),
        "LLM_GROQ_API_KEY": "present" if os.getenv("LLM_GROQ_API_KEY") else "",
        "LLM_GROQ_MODEL": os.getenv("LLM_GROQ_MODEL", ""),
        "LLM_CLOUDFLARE_ACCOUNT_ID": "present" if os.getenv("LLM_CLOUDFLARE_ACCOUNT_ID") else "",
        "LLM_CLOUDFLARE_API_TOKEN": "present" if os.getenv("LLM_CLOUDFLARE_API_TOKEN") else "",
        "DB_URL": "present" if os.getenv("DB_URL") else "",
        "DB_AUTH_TOKEN": "present" if os.getenv("DB_AUTH_TOKEN") else "",
        "TELEGRAM_BOT_TOKEN": "present" if os.getenv("TELEGRAM_BOT_TOKEN") else "",
        "TELEGRAM_OWNER_CHAT_ID": os.getenv("TELEGRAM_OWNER_CHAT_ID", ""),
        "TELEGRAM_WEBHOOK_SECRET": "present" if os.getenv("TELEGRAM_WEBHOOK_SECRET") else "",
        "GH_DISPATCH_PAT": "present" if os.getenv("GH_DISPATCH_PAT") else "",
        "META_APP_ID": os.getenv("META_APP_ID", ""),
        "META_APP_SECRET": "present" if os.getenv("META_APP_SECRET") else "",
        "FB_PAGE_ID": os.getenv("FB_PAGE_ID", ""),
        "FB_PAGE_ACCESS_TOKEN": "present" if os.getenv("FB_PAGE_ACCESS_TOKEN") else "",
        "IG_USER_ID": os.getenv("IG_USER_ID", ""),
        "IG_ACCESS_TOKEN": "present" if os.getenv("IG_ACCESS_TOKEN") else "",
        "META_API_VERSION": os.getenv("META_API_VERSION", ""),
        "PUBLISH_MODE": os.getenv("PUBLISH_MODE", ""),
        "DRY_RUN": os.getenv("DRY_RUN", ""),
        "MEDIA_BASE_URL": os.getenv("MEDIA_BASE_URL", ""),
    }
    missing = [k for k, v in required.items() if not v]
    providers = os.getenv("LLM_PROVIDERS", "")
    if providers != "groq,cloudflare":
        missing.append(f"LLM_PROVIDERS={providers!r} (expected 'groq,cloudflare')")
    model = os.getenv("LLM_GROQ_MODEL", "")
    if model != "openai/gpt-oss-120b":
        missing.append(f"LLM_GROQ_MODEL={model!r} (expected openai/gpt-oss-120b - "
                       "llama-3.3-70b-versatile is Enterprise-only now)")
    if missing:
        record("environment", "FAIL", "missing/incorrect: " + ", ".join(missing))
    else:
        record("environment", "PASS",
               f"all {len(required)} names present; providers={providers}; "
               f"mode={os.getenv('PUBLISH_MODE')} dry_run={os.getenv('DRY_RUN')}")


def check_telegram(send_test: bool) -> None:
    token = config.telegram_token
    owner = config.telegram_owner_chat_id
    if not token or not owner:
        record("telegram_auth", "BLOCKED", "TELEGRAM_BOT_TOKEN/TELEGRAM_OWNER_CHAT_ID missing")
        return
    base = f"https://api.telegram.org/bot{token}"
    try:
        with httpx.Client(timeout=30) as http:
            me = http.get(f"{base}/getMe").json()
            if not me.get("ok"):
                record("telegram_auth", "FAIL", f"getMe failed: {me.get('description')}")
                return
            bot = me["result"]
            record("telegram_auth", "PASS",
                   f"bot @{bot.get('username')} id={bot.get('id')} "
                   f"can_join_groups={bot.get('can_join_groups')}")

            info = http.get(f"{base}/getWebhookInfo").json().get("result", {})
            url = info.get("url") or ""
            record("telegram_webhook", "PASS" if url else "BLOCKED",
                   (f"webhook set: {url} pending={info.get('pending_update_count', 0)} "
                    f"last_error={info.get('last_error_message') or 'none'}")
                   if url else
                   "no webhook configured - inbound must use the scheduled poll fallback")

            if send_test:
                resp = http.post(f"{base}/sendMessage", json={
                    "chat_id": owner,
                    "text": "🧪 [اختبار اتصال] هذا رسالة تحقق واحدة من فريق Saqr AI — "
                            "المسار الخارجي يعمل. ستجد رد المدير التنفيذي بعد وصول رسالتك إليه.",
                }).json()
                if resp.get("ok"):
                    record("telegram_outbound", "PASS",
                           f"test message delivered to owner chat, message_id="
                           f"{resp['result'].get('message_id')}")
                else:
                    record("telegram_outbound", "FAIL",
                           f"sendMessage failed: {resp.get('description')}")
    except httpx.HTTPError as exc:
        record("telegram_auth", "FAIL", f"network: {type(exc).__name__}")


def _complete(base: str, key: str, model: str, provider: str) -> None:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with the single word: pong"}],
        "max_tokens": 1024,  # GLM-4.7-flash reasons first: a tiny cap leaves content empty
        "temperature": 0,
    }
    started = time.monotonic()
    try:
        with httpx.Client(timeout=45) as http:
            resp = http.post(f"{base.rstrip('/')}/chat/completions", json=payload,
                             headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as exc:
        record(f"llm_{provider.lower()}", "FAIL", f"network: {type(exc).__name__}: {exc}")
        return
    seconds = round(time.monotonic() - started, 2)
    if resp.status_code == 429:
        record(f"llm_{provider.lower()}", "FAIL",
               f"HTTP 429 rate limited (retry-after={resp.headers.get('retry-after')})")
        return
    if resp.status_code >= 400:
        evidence = f"HTTP {resp.status_code}: {resp.text[:200]}"
        if resp.status_code == 404 and "model_not_found" in resp.text:
            # list what this key CAN use, so the fix is evidence-based
            try:
                with httpx.Client(timeout=30) as http:
                    models = http.get(f"{base.rstrip('/')}/models",
                                      headers={"Authorization": f"Bearer {key}"}).json()
                ids = [m.get("id") for m in models.get("data", [])][:40]
                evidence += f" | available models for this key: {ids}"
            except Exception as exc:  # evidence must show WHY the listing failed too
                evidence += f" | model listing failed: {type(exc).__name__}: {exc}"[:400]
        record(f"llm_{provider.lower()}", "FAIL", evidence)
        return
    try:
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        record(f"llm_{provider.lower()}", "FAIL", f"unparseable response: {exc}")
        return
    if not content or not str(content).strip():
        record(f"llm_{provider.lower()}", "FAIL", f"empty content in response: {str(data)[:200]}")
        return
    record(f"llm_{provider.lower()}", "PASS",
           f"model={data.get('model', model)} reply={str(content).strip()[:40]!r} "
           f"in {seconds}s tokens={usage.get('prompt_tokens')}/{usage.get('completion_tokens')}")


def check_llm() -> None:
    groq = config.provider_cfg("GROQ")
    if groq:
        _complete(groq["base_url"], groq["api_key"], groq["model"], "Groq")
    else:
        record("llm_groq", "BLOCKED", "LLM_GROQ_API_KEY/BASE_URL missing")
    cf = config.provider_cfg("CLOUDFLARE")
    if cf:
        _complete(cf["base_url"], cf["api_key"], cf["model"], "Cloudflare")
    else:
        record("llm_cloudflare", "BLOCKED", "LLM_CLOUDFLARE_ACCOUNT_ID/API_TOKEN missing")


def check_db() -> None:
    from saqr_team.db import Database

    url = config.db_url
    if not url.startswith(("libsql://", "http://", "https://")):
        record("database", "BLOCKED",
               f"DB_URL is not remote ({url.split(':')[0]}:) - state would NOT survive "
               "between GitHub Actions runs")
        return
    try:
        db = Database()
        if not db.ping():
            record("database", "FAIL", "ping returned false")
            return
        db.migrate()
        probe_key, probe_value = "verify_probe", f"probe-{int(time.time())}"
        db.set_setting(probe_key, probe_value)
        second = Database()  # a genuinely separate connection
        read_back = second.get_setting(probe_key)
        if read_back != probe_value:
            record("database", "FAIL", f"second connection read {read_back!r}")
            return
        second.execute("UPDATE settings SET value=? WHERE key=?", (probe_value + "-u", probe_key))
        updated = db.get_setting(probe_key)
        db.execute("DELETE FROM settings WHERE key=?", (probe_key,))
        gone = second.get_setting(probe_key)
        counts = {
            t: db.one(f"SELECT COUNT(*) AS n FROM {t}")["n"]
            for t in ("settings", "conversations", "messages", "tasks", "content_items",
                      "publish_log", "decisions")
        }
        ok = updated == probe_value + "-u" and gone is None
        record("database", "PASS" if ok else "FAIL",
               f"round-trip via second connection ok={ok}; existing state across runs: "
               + json.dumps(counts))
        second.close()
        db.close()
    except Exception as exc:
        record("database", "FAIL", f"{type(exc).__name__}: {exc}")


def check_meta() -> None:
    from saqr_team.platforms.graph import GraphClient, GraphError, fb_page_token

    if not (config.fb_page_token and config.meta_app_id and config.meta_app_secret):
        record("meta_auth", "BLOCKED", "META_APP_ID/SECRET or FB_PAGE_ACCESS_TOKEN missing")
        return
    try:
        # 1) token validity (read-only debug endpoint)
        debug = GraphClient(f"{config.meta_app_id}|{config.meta_app_secret}").get(
            "debug_token", input_token=config.fb_page_token)
        res = debug.get("data", {})
        if not res.get("is_valid"):
            record("meta_auth", "FAIL", f"page token invalid: {res.get('error', {}).get('message')}")
            return
        record("meta_auth", "PASS",
               f"page token valid, expires_at={res.get('expires_at', 0)} "
               f"scopes({len(res.get('scopes', []))})={','.join(res.get('scopes', []))}")

        # 2) token type: publish + insights require a PAGE token (#190). A
        #    stored user token is exchanged via /me/accounts (fb_page_token);
        #    debug the token actually in use to learn its type and scopes.
        eff = fb_page_token()
        tok_type = str(res.get("type", "?"))
        if tok_type == "PAGE":
            record("facebook_token_exchange", "PASS", "stored token is already a Page token")
        elif eff != config.fb_page_token:
            record("facebook_token_exchange", "PASS",
                   f"stored {tok_type} token exchanged for the Page token via /me/accounts")
        else:
            record("facebook_token_exchange", "FAIL",
                   f"stored {tok_type} token is not a Page token and /me/accounts yielded none "
                   "- FB publish/insights fail with #190 - refresh FB_PAGE_ACCESS_TOKEN "
                   "(docs/META_SETUP.md §3)")
        used = GraphClient(f"{config.meta_app_id}|{config.meta_app_secret}").get(
            "debug_token", input_token=eff)
        # page-token debug can omit `scopes`; fall back to the stored token's
        # (user tokens always report them) so an omitted field can't fake a FAIL
        used_scopes = set((used.get("data") or {}).get("scopes") or [])
        stored_scopes = set(res.get("scopes") or [])
        scopes = used_scopes or stored_scopes
        has_posts = "pages_manage_posts" in scopes
        record("facebook_publish_scope", "PASS" if has_posts else "FAIL",
               f"pages_manage_posts {'granted' if has_posts else 'missing'} "
               f"(from {'page-token debug' if used_scopes else 'stored-token debug'}; "
               f"stored_scopes={len(stored_scopes)} page_scopes={len(used_scopes)})")

        # 2b) page identity + publishing permission
        page = GraphClient(eff).get(
            f"{config.fb_page_id}", fields="id,name")
        record("facebook", "PASS",
               f"page id={page.get('id')} name={page.get('name')!r} "
               f"(configured {config.fb_page_id})")

        # 3) insights read capability - exactly the metrics collect_insights() uses
        from saqr_team.platforms.insights import POST_METRICS, PROFILE_METRICS

        fb_metric, _, fb_period = PROFILE_METRICS["facebook"]
        try:
            ins = GraphClient(eff).get(
                f"{config.fb_page_id}/insights", metric=fb_metric, period=fb_period)
            series = len(ins.get("data", []))
            note = "" if series else (" - empty (Page Insights need 100+ Page likes "
                                      "per Meta's documented limit)")
            record("facebook_insights", "PASS",
                   f"read {series} metric series ({fb_metric}/{fb_period}){note}")
        except GraphError as exc:
            record("facebook_insights", "FAIL", str(exc))

        # 3b) post-level metrics against a REAL existing post (read-only).
        #     One invalid name makes Meta reject the whole request (#100), so
        #     this proves the exact POST_METRICS set before the first publish.
        _probe_post_insights(GraphClient(eff), config.fb_page_id,
                             POST_METRICS["facebook"], "facebook_post_insights",
                             list_path=f"{config.fb_page_id}/posts")

        # 4) instagram identity + link to the page
        ig = GraphClient(config.ig_token).get(f"{config.ig_user_id}",
                                              fields="id,username")
        record("instagram", "PASS",
               f"ig id={ig.get('id')} username={ig.get('username')!r} "
               f"(configured {config.ig_user_id})")
        try:
            link = GraphClient(eff).get(
                f"{config.fb_page_id}", fields="instagram_business_account")
            linked = ((link.get("instagram_business_account") or {}).get("id"))
            record("instagram_page_link",
                   "PASS" if linked == config.ig_user_id else "FAIL",
                   f"page points at instagram_business_account={linked}")
        except GraphError as exc:
            record("instagram_page_link", "FAIL", str(exc))

        # 5) IG insights read capability - the metric the analytics pipeline reads
        ig_metric, _, ig_period = PROFILE_METRICS["instagram"]
        try:
            ig_ins = GraphClient(config.ig_token).get(
                f"{config.ig_user_id}/insights", metric=ig_metric, period=ig_period)
            series = len(ig_ins.get("data", []))
            note = "" if series else (" - empty (Meta hides follower_count below "
                                      "100 followers - documented limit)")
            record("instagram_insights", "PASS",
                   f"read {series} metric series ({ig_metric}/{ig_period}){note}")
        except GraphError as exc:
            record("instagram_insights", "FAIL", str(exc))

        # 5b) IG post-level metrics against REAL existing media (read-only)
        _probe_post_insights(GraphClient(config.ig_token), config.ig_user_id,
                             POST_METRICS["instagram"], "instagram_post_insights",
                             list_path=f"{config.ig_user_id}/media")
    except GraphError as exc:
        record("meta_auth", "FAIL", str(exc))


def _probe_post_insights(client, owner_id: str, wanted: list[str], label: str,
                         *, list_path: str) -> None:
    """Read one real post/media and request the exact metric set collect_insights
    will send. SKIP (never FAIL) when the account has no content yet."""
    from saqr_team.platforms.graph import GraphError

    try:
        listing = client.get(list_path, fields="id", limit=1)
        items = listing.get("data") or []
        if not items:
            record(label, "SKIP", "no published content yet - metric set will be "
                                  "verified by the first analytics run")
            return
        target = items[0]["id"]
        payload = client.get(f"{target}/insights", metric=",".join(wanted))
        returned = [d.get("name") for d in payload.get("data", [])]
        absent = [m for m in wanted if m not in returned]
        # Meta accepting the request proves the metric NAMES; empty data only
        # means that post has no data yet (or no likes) - not a config defect
        record(label, "PASS",
               f"content {target}: Meta accepted the request; returned={returned}"
               + (f"; not returned (no data yet)={absent}" if absent else ""))
    except GraphError as exc:
        # a #100 here means one of OUR metric names is wrong - fix insights.py
        record(label, "FAIL", f"{exc} | requested={wanted}")


def check_media() -> None:
    base = (os.getenv("MEDIA_BASE_URL") or "").rstrip("/")
    if not base:
        record("media_hosting", "BLOCKED", "MEDIA_BASE_URL missing")
        return
    try:
        with httpx.Client(timeout=30, follow_redirects=True) as http:
            root = http.get(f"{base}/")
            home_ok = root.status_code == 200
            record("media_hosting", "PASS" if home_ok else "FAIL",
                   f"GET {base}/ -> {root.status_code} {root.headers.get('content-type')}")

            # an actual asset proves the delivery pipeline, not just a landing page
            candidates = sorted(Path("media_public").glob("*.png")) if Path("media_public").exists() else []
            if candidates:
                name = candidates[-1].name
                asset = http.get(f"{base}/{name}")
                ctype = asset.headers.get("content-type", "")
                ok = asset.status_code == 200 and "image" in ctype and len(asset.content) > 5000
                record("media_url_retrieval", "PASS" if ok else "FAIL",
                       f"GET {base}/{name} -> {asset.status_code} {ctype} "
                       f"{len(asset.content)} bytes")
            else:
                record("media_url_retrieval", "BLOCKED",
                       "no asset in media_public yet - retrieval will be verified after "
                       "the first graphic is delivered")
    except httpx.HTTPError as exc:
        record("media_hosting", "FAIL", f"network: {type(exc).__name__}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send-test", action="store_true",
                        help="send ONE connection-test message to the owner chat")
    args = parser.parse_args(argv)

    load_dotenv()
    setup("WARNING")
    _secrets_from_env()

    check_env()
    check_telegram(args.send_test)
    check_llm()
    check_db()
    check_meta()
    check_media()

    bad = [r for r in REPORT if r["status"] in {"FAIL", "BLOCKED"}]
    print("\n=== SUMMARY ===")
    for row in REPORT:
        print(f"{row['status']:8} {row['component']:24} {row['evidence'][:220]}")
    print(f"\n{len(REPORT)} checks, {len(bad)} failed/blocked")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
