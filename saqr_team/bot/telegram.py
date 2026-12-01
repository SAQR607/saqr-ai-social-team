"""Outbound Telegram transport (aiogram). Kept separate from commands so the
handlers stay network-free and testable."""

from __future__ import annotations

import asyncio
from typing import Any

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from ..config import config
from ..log import event
from .commands import Reply


def _now_iso() -> str:
    from datetime import datetime

    return datetime.now(config.tz).strftime("%Y-%m-%d %H:%M:%S")


def build_keyboard(buttons: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup | None:
    """[[ (label, callback_data) ]] -> aiogram inline keyboard. '__noop__' is a separator."""
    if not buttons:
        return None
    rows = [
        [InlineKeyboardButton(text=label, callback_data=data) for label, data in row]
        for row in buttons
        if row
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def send(chat_id: str, replies: list[Reply], token: str | None = None) -> int:
    """Send every reply. Returns how many were delivered; a failure is logged, not raised."""
    token = token or config.telegram_token
    if not token:
        event("telegram.not_configured", chat_id=chat_id)
        return 0

    async def _run() -> int:
        sent = 0
        bot = Bot(token=token)
        try:
            for reply in replies:
                if not reply.text:
                    continue
                # plain text: LLM/Arabic output contains characters Markdown rejects,
                # and a parse error must never swallow a reply
                await bot.send_message(
                    chat_id=chat_id,
                    text=reply.text,
                    reply_markup=build_keyboard(reply.buttons),
                    disable_web_page_preview=True,
                )
                sent += 1
        finally:
            await bot.session.close()
        return sent

    try:
        return asyncio.run(_run())
    except Exception as exc:  # the command already ran - never lose it over a send error
        event("telegram.send_failed", chat_id=chat_id, error=str(exc)[:300])
        return 0


def flush_pending(db: Any = None, token: str | None = None) -> dict[str, int]:
    """Send every pending `telegram_replies` row (director answers, approval asks).

    A row is marked sent ONLY after Telegram accepted it, so a crashed run retries
    on the next flush instead of losing the reply.
    """
    from ..db import get_db

    db = db or get_db()
    token = token or config.telegram_token
    rows = db.query(
        "SELECT id, chat_id, text FROM telegram_replies WHERE status='pending' ORDER BY id"
    )
    if not rows:
        return {"pending": 0, "sent": 0}
    if not token:
        event("telegram.flush_skipped", reason="no token", pending=len(rows))
        return {"pending": len(rows), "sent": 0}

    async def _run() -> int:
        sent = 0
        bot = Bot(token=token)
        try:
            for row in rows:
                try:
                    await bot.send_message(
                        chat_id=row["chat_id"], text=row["text"],
                        disable_web_page_preview=True,
                    )
                except Exception as exc:  # keep it pending; next flush retries
                    event("telegram.flush_failed", reply_id=row["id"],
                          error=str(exc)[:300])
                    continue
                db.execute(
                    "UPDATE telegram_replies SET status='sent', sent_at=? WHERE id=?",
                    (_now_iso(), row["id"]),
                )
                sent += 1
        finally:
            await bot.session.close()
        return sent

    try:
        sent = asyncio.run(_run())
    except Exception as exc:
        event("telegram.flush_failed", error=str(exc)[:300])
        sent = 0
    event("telegram.flushed", pending=len(rows), sent=sent)
    return {"pending": len(rows) - sent, "sent": sent}
