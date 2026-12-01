"""Telegram command handlers.

Pure: (update, db) -> [Reply]. No network, no side effects, so every command is unit
testable. Sending happens in .telegram, so a failure to send never loses a command.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import config
from ..db import Database, get_db
from ..orchestrator.queue import ContentStore, TaskQueue
from ..orchestrator.states import Approval, ContentStatus

BUTTONS_PER_PAGE = 6


@dataclass
class Reply:
    text: str
    buttons: list[list[tuple[str, str]]] = field(default_factory=list)
    # tasks to enqueue before replying (e.g. ask the Executive Director)
    enqueue: list[tuple[str, dict]] = field(default_factory=list)


UNAUTHORISED = "⛔ غير مصرح لك باستخدام هذا البوت."

HELP = """🛂 مركز تحكم فريق Saqr AI

الوكلاء والمهام:
/status — حالة الوكلاء والطابور والأخطاء
/report — تقرير آخر 7 أيام
/calendar — التقويم الأسبوعي
/trend — فرص الاتجاهات الحالية
/errors — آخر الأخطاء

النشر:
/mode — اختيار وضع النشر (A تلقائي / B موافقة كاملة / C هجين)
/approve <معرّف> · /reject <معرّف> · /revise <معرّف> <السبب>

التحكم:
/pause — إيقاف الإنتاج · /resume — استئناف
أي رسالة أخرى تذهب إلى المدير التنفيذي مباشرة."""


def _owner(update: dict[str, Any]) -> tuple[bool, str]:
    chat = (
        (update.get("message") or {}).get("chat")
        or (update.get("callback_query") or {}).get("message", {}).get("chat")
        or (update.get("callback_query") or {}).get("from")
    )
    chat_id = str(chat.get("id")) if chat else ""
    return (bool(chat_id) and chat_id == config.telegram_owner_chat_id, chat_id)


def _text(update: dict[str, Any]) -> str:
    if update.get("message", {}).get("text"):
        return update["message"]["text"]
    if update.get("callback_query", {}).get("data"):
        return f"__callback__ {update['callback_query']['data']}"
    return ""


# --------------------------------------------------------------------------- #
# formatting helpers
# --------------------------------------------------------------------------- #
def _mode_line(db: Database) -> str:
    labels = {"A": "A — أتمتة كاملة", "B": "B — موافقة كاملة", "C": "C — هجين (الافتراضي)"}
    return f"وضع النشر الحالي: {labels[db.publish_mode]}"


def _content_label(row: dict[str, Any]) -> str:
    return f"{row['id']} · {row['topic'][:40]} · {row['platform']} · {row['status']}"


# --------------------------------------------------------------------------- #
# command handlers
# --------------------------------------------------------------------------- #
def _status(db: Database) -> Reply:
    queue = TaskQueue(db)
    active = queue.active()
    errors = queue.recent_errors(3)
    by_status = db.query(
        "SELECT status, COUNT(*) AS n FROM content_items GROUP BY status ORDER BY n DESC"
    )
    lines = ["📊 حالة المنظمة", _mode_line(db)]
    lines.append(f"متوقف: {'نعم ⏸' if db.paused else 'لا ▶️'}")
    lines.append(
        f"مهام نشطة: {len(active)}"
        + ("" if not active else " → " + ", ".join(t["type"] for t in active[:5]))
    )
    if by_status:
        lines.append("المحتوى: " + ", ".join(f"{r['status']} {r['n']}" for r in by_status))
    else:
        lines.append("لا يوجد محتوى بعد.")
    if errors:
        lines.append("⚠️ أخطاء حديثة:")
        lines += [f"• {e['type']}: {(e['error'] or '')[:80]}" for e in errors]
    else:
        lines.append("لا أخطاء.")
    buttons = [[("📅 /status", "noop:"), ("🗓 /calendar", "noop:")], [("⏸ /pause", "noop:")]]
    return Reply("\n".join(lines), buttons)


def _report(db: Database) -> Reply:
    rows = db.query(
        "SELECT platform, metric, SUM(value) AS total FROM analytics_daily "
        "WHERE collected_at >= datetime('now', '-7 days') GROUP BY platform, metric"
    )
    if not rows:
        return Reply(
            "📈 تقرير آخر 7 أيام\n\n"
            "لا توجد مقاييس منشورة بعد — لم يُنشر أي محتوى أو لم تُمنح صلاحية قراءة "
            "التحليلات من Meta بعد. (لا أُقدَّم أرقام غير موجودة.)"
        )
    lines = ["📈 تقرير آخر 7 أيام"]
    lines += [f"• {r['platform']} · {r['metric']}: {round(r['total'])}" for r in rows]
    return Reply("\n".join(lines))


def _calendar(db: Database, page: int = 0) -> Reply:
    items = ContentStore(db).upcoming()
    if not items:
        return Reply("🗓 التقويم\nلا توجد عناصر مجدولة أو مخطط لها بعد.")
    start = page * BUTTONS_PER_PAGE
    visible = items[start : start + BUTTONS_PER_PAGE]
    lines = ["🗓 التقويم (الأقرب أولاً)"]
    lines += [f"• {_content_label(i)}" for i in visible]
    buttons: list[list[tuple[str, str]]] = [[(i["id"], f"view:{i['id']}")] for i in visible]
    nav: list[tuple[str, str]] = []
    if page > 0:
        nav.append(("◀ السابق", f"cal:{page - 1}"))
    if start + BUTTONS_PER_PAGE < len(items):
        nav.append(("التالي ▶", f"cal:{page + 1}"))
    if nav:
        buttons.append(nav)
    buttons.append([("🕐 /status", "noop:")])
    return Reply("\n".join(lines), buttons)


def _trend(db: Database) -> Reply:
    rows = db.query(
        "SELECT id, title, source_url, status FROM trends ORDER BY potential DESC LIMIT 5"
    )
    if not rows:
        return Reply("🔎 فرص الاتجاهات\nلا توجد فرص مُجمّعة بعد — سيعمل وكيل الاتجاهات في المرحلة 5.")
    lines = ["🔎 أهم الفرص"]
    lines += [f"• {r['title'][:70]}\n  {r['source_url']}  ({r['status']})" for r in rows]
    return Reply("\n".join(lines))


def _errors(db: Database) -> Reply:
    rows = TaskQueue(db).recent_errors(10)
    if not rows:
        return Reply("✅ لا توجد مهام فاشلة.")
    lines = ["⚠️ مهام فاشلة"]
    lines += [
        f"• {r['id']} · {r['type']} · محاولة {r['attempts']} · {(r['error'] or '')[:100]}"
        for r in rows
    ]
    return Reply("\n".join(lines))


def _mode(db: Database, value: str | None) -> Reply:
    if value:
        if value not in {"A", "B", "C"}:
            return Reply("الوضع يكون A أو B أو C فقط. مثال: /mode C")
        db.set_setting("publish_mode", value)
        return Reply(f"✅ تم تغيير وضع النشر إلى {value}.\n{_mode_line(db)}")
    return Reply(
        _mode_line(db),
        [[("A تلقائي", "mode:A"), ("B موافقة كاملة", "mode:B"), ("C هجين", "mode:C")]],
    )


def _pause(db: Database, paused: bool) -> Reply:
    db.set_setting("paused", "1" if paused else "0")
    if paused:
        return Reply("⏸ تم إيقاف الإنتاج. لا شيء سيُنشر حتى /resume .")
    return Reply("▶️ تم استئناف الإنتاج.")


def _item_action(db: Database, action: str, content_id: str, reason: str = "") -> Reply:
    store = ContentStore(db)
    item = store.get(content_id)
    if not item:
        return Reply(f"لم أجد عنصرًا بالمعرّف {content_id}")
    try:
        if action == "approve":
            store.set_approval(content_id, Approval.APPROVED)
            store.transition(content_id, ContentStatus.APPROVED, note=f"owner approved: {reason or 'ok'}")
            # approval is the publish trigger in modes A/C - without this the item waits forever
            TaskQueue(db).add("publish", {"content_id": content_id}, content_id=content_id)
            return Reply(f"✅ تمت الموافقة على {content_id} — سيُنشر في الدورة القادمة.")
        if action == "reject":
            store.set_approval(content_id, Approval.REJECTED)
            store.transition(content_id, ContentStatus.REJECTED, note=f"owner rejected: {reason or '-'}")
            return Reply(f"🚫 رُفض {content_id}.")
        store.set_approval(content_id, Approval.REVISION)
        store.transition(content_id, ContentStatus.PLANNED, note=f"owner revision: {reason or '-'}")
        TaskQueue(db).add("produce", {"content_id": content_id, "revision": reason},
                          content_id=content_id)
        return Reply(f"🔁 أُعيد {content_id} للتحرير. سبب التعديل: {reason or 'غير محدد'}")
    except ValueError:
        # illegal transition (e.g. approving something already published)
        return Reply(f"⚠️ لا يمكن تنفيذ هذا على {content_id} في وضعه الحالي: {item['status']}")


def _view(db: Database, content_id: str) -> Reply:
    item = ContentStore(db).get(content_id)
    if not item:
        return Reply(f"لم أجد {content_id}")
    buttons = [
        [("✅ موافقة", f"approve:{content_id}"), ("🚫 رفض", f"reject:{content_id}")],
        [("🔁 تعديل", f"revise:{content_id}"), ("🔙 رجوع", "noop:")],
    ]
    return Reply(
        f"📄 {item['id']}\n"
        f"الموضوع: {item['topic']}\n"
        f"العمود: {item['pillar']} · المنصة: {item['platform']} · الصيغة: {item['format']}\n"
        f"الحالة: {item['status']} · الموافقة: {item['approval']}\n"
        f"الخطاف: {item['hook'] or '—'}\n\n{item['body'] or '—'}",
        buttons,
    )


# --------------------------------------------------------------------------- #
# dispatcher
# --------------------------------------------------------------------------- #
def handle(update: dict[str, Any], db: Database | None = None) -> list[Reply]:
    db = db or get_db()
    authorised, _chat_id = _owner(update)
    if not authorised:
        return [Reply(UNAUTHORISED)]

    raw = _text(update).strip()
    if not raw:
        return [Reply(HELP, [[("/status", "noop:"), ("/calendar", "noop:")]])]
    if raw.startswith("__callback__ "):
        return _callback(raw.removeprefix("__callback__ "), db)

    parts = raw.split(maxsplit=3)
    cmd = parts[0].split("@")[0].lower()
    arg = parts[1] if len(parts) > 1 else ""

    if cmd in {"/start", "/help"}:
        return [Reply(HELP, [[("/status", "noop:"), ("/calendar", "noop:")]])]
    if cmd == "/status":
        return [_status(db)]
    if cmd == "/report":
        return [_report(db)]
    if cmd == "/calendar":
        return [_calendar(db, int(arg) if arg.isdigit() else 0)]
    if cmd == "/trend":
        return [_trend(db)]
    if cmd == "/errors":
        return [_errors(db)]
    if cmd == "/mode":
        return [_mode(db, arg.upper() or None)]
    if cmd == "/pause":
        return [_pause(db, True)]
    if cmd == "/resume":
        return [_pause(db, False)]
    if cmd in {"/approve", "/reject", "/revise"}:
        if not arg:
            return [Reply(f"استخدم: {cmd} CNT-20261127-AB12CD")]
        reason = parts[3] if len(parts) > 3 else (parts[2] if len(parts) > 2 else "")
        action = {"/approve": "approve", "/reject": "reject", "/revise": "revise"}[cmd]
        return [_item_action(db, action, arg, reason)]

    # Anything else goes to the Executive Director.
    return [
        Reply(
            "📨 وصلت رسالتك إلى المدير التنفيذي — سيجيب عليك هنا بعد تنفيذ المهمة.",
            enqueue=[("director_message", {"text": raw})],
        )
    ]


def _callback(data: str, db: Database) -> list[Reply]:
    action, _, rest = data.partition(":")
    if action == "cal":
        return [_calendar(db, int(rest or 0))]
    if action == "view":
        return [_view(db, rest)]
    if action == "mode":
        return [_mode(db, rest)]
    if action in {"approve", "reject", "revise"}:
        return [_item_action(db, action, rest)]
    if action in {"noop", "__cb_status__", "__cb_calendar__"}:
        return []
    return [Reply("أمر غير معروف.")]


def update_from_client_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return payload.get("update", payload)
