/**
 * SAQR Telegram gateway - a relay, not an agent system.
 *
 *   Telegram --> validate secret --> validate owner chat id --> acknowledge
 *                                          |
 *                                          +--> GitHub repository_dispatch (telegram_update)
 *
 * GitHub Actions then runs the real command handler in Python and replies itself.
 * Anything that fails to dispatch returns 500 so Telegram retries; the database
 * de-duplicates on update_id, so a retry can never execute a command twice.
 */

const TG = (token, method) => `https://api.telegram.org/bot${token}/${method}`;

function chatIdOf(update) {
  const from =
    update.message?.chat?.id ??
    update.edited_message?.chat?.id ??
    update.callback_query?.message?.chat?.id ??
    update.callback_query?.from?.id;
  return from === undefined || from === null ? null : String(from);
}

async function telegram(token, method, payload) {
  const res = await fetch(TG(token, method), {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
  return res.ok;
}

/** Instant acknowledgement - the owner never wonders whether the command arrived. */
async function acknowledge(update, env) {
  try {
    if (update.callback_query) {
      await telegram(env.BOT_TOKEN, "answerCallbackQuery", {
        callback_query_id: update.callback_query.id,
        text: "تم الاستلام، جاري التنفيذ…",
      });
      return;
    }
    const text = update.message?.text ?? "";
    if (!text) return;
    await telegram(env.BOT_TOKEN, "sendMessage", {
      chat_id: chatIdOf(update),
      text: "⏳ تم استلام الأمر — جاري التنفيذ…",
    });
  } catch {
    /* acknowledgement is best effort - the command still runs */
  }
}

export default {
  async fetch(request, env, ctx) {
    if (request.method === "GET") {
      return new Response("saqr-telegram-gateway", { status: 200 });
    }
    if (request.method !== "POST") return new Response("method not allowed", { status: 405 });

    const secret = request.headers.get("x-telegram-bot-api-secret-token");
    if (!secret || secret !== env.WEBHOOK_SECRET) {
      return new Response("forbidden", { status: 403 });
    }

    let update;
    try {
      update = await request.json();
    } catch {
      return new Response("bad json", { status: 400 });
    }
    if (!update || typeof update.update_id !== "number") {
      return new Response("ok"); // not something we handle, but never retry it
    }

    const chatId = chatIdOf(update);
    if (chatId === null) return new Response("ok");

    // Owner authorisation. The Python side checks again - two independent gates.
    if (chatId !== String(env.OWNER_CHAT_ID)) {
      await telegram(env.BOT_TOKEN, "sendMessage", {
        chat_id: chatId,
        text: "⛔ غير مصرح لك باستخدام هذا البوت.",
      });
      return new Response("ok");
    }

    ctx.waitUntil(acknowledge(update, env));

    // Keep the payload small: Telegram messages are <= 4096 chars and GitHub
    // rejects oversized client_payload bodies.
    const payload = { ...update };
    if (payload.message?.text && payload.message.text.length > 3500) {
      payload.message.text = payload.message.text.slice(0, 3500);
    }

    const dispatch = await fetch(
      `https://api.github.com/repos/${env.REPO_OWNER}/${env.REPO_NAME}/dispatches`,
      {
        method: "POST",
        headers: {
          authorization: `Bearer ${env.DISPATCH_TOKEN}`,
          accept: "application/vnd.github+json",
          "content-type": "application/json",
          "x-github-api-version": "2022-11-28",
        },
        body: JSON.stringify({ event_type: "telegram_update", client_payload: { update: payload } }),
      }
    );

    if (!dispatch.status || dispatch.status >= 300) {
      // 5xx -> Telegram retries -> update_id primary key prevents double execution
      return new Response(`dispatch ${dispatch.status}`, { status: 502 });
    }
    return new Response("ok", { status: 200 });
  },
};
