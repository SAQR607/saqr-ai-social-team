"""Outbound Telegram transport (aiogram). Kept separate from commands so the
handlers stay network-free and testable."""

from __future__ import annotations

import asyncio

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from ..config import config
from ..log import event
from .commands import Reply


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
                await bot.send_message(
                    chat_id=chat_id,
                    text=reply.text,
                    parse_mode="Markdown",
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
