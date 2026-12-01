import { test } from "node:test";
import assert from "node:assert/strict";

const gateway = (await import(new URL("../src/index.js", import.meta.url).href)).default;

const ENV = {
  WEBHOOK_SECRET: "s3cret",
  OWNER_CHAT_ID: "111222333",
  BOT_TOKEN: "123:abc",
  DISPATCH_TOKEN: "ghp_dummy",
  REPO_OWNER: "SAQR607",
  REPO_NAME: "saqr-ai-social-team",
};

const CTX = { waitUntil: (p) => p };

function post(body, headers = {}) {
  return new Request("https://gw.example/", {
    method: "POST",
    headers: { "content-type": "application/json", "x-telegram-bot-api-secret-token": "s3cret", ...headers },
    body: JSON.stringify(body),
  });
}

/** Captures outbound calls instead of hitting the network. */
function record() {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), init });
    if (String(url).includes("/dispatches")) {
      return new Response(null, { status: 204 });
    }
    return new Response('{"ok":true}', { status: 200 });
  };
  return calls;
}

const UPDATE = (text, chatId = "111222333") => ({
  update_id: 42,
  message: { chat: { id: chatId }, text, from: { id: chatId } },
});

test("rejects a missing or wrong webhook secret", async () => {
  record();
  const res = await gateway.fetch(post(UPDATE("/status"), { "x-telegram-bot-api-secret-token": "nope" }), ENV, CTX);
  assert.equal(res.status, 403);
});

test("GET answers a health string", async () => {
  const res = await gateway.fetch(new Request("https://gw.example/", { method: "GET" }), ENV, CTX);
  assert.equal(res.status, 200);
  assert.match(await res.text(), /saqr-telegram-gateway/);
});

test("ignores updates without update_id", async () => {
  const calls = record();
  const res = await gateway.fetch(post({ message: { text: "hi" } }), ENV, CTX);
  assert.equal(res.status, 200);
  assert.equal(calls.length, 0);
});

test("refuses an unauthorised chat id without leaking anything", async () => {
  const calls = record();
  const res = await gateway.fetch(post(UPDATE("/status", "999000111")), ENV, CTX);
  assert.equal(res.status, 200); // never make Telegram retry
  assert.equal(calls.length, 1); // only the refusal message, no dispatch
  assert.match(calls[0].url, /sendMessage/);
  assert.match(JSON.parse(calls[0].init.body).text, /غير مصرح/);
});

test("forwards an authorised command to GitHub Actions", async () => {
  const calls = record();
  const res = await gateway.fetch(post(UPDATE("/status")), ENV, CTX);
  assert.equal(res.status, 200);
  const dispatch = calls.find((c) => c.url.includes("/dispatches"));
  assert.ok(dispatch, "dispatch call missing");
  const payload = JSON.parse(dispatch.init.body);
  assert.equal(payload.event_type, "telegram-update");
  assert.equal(payload.client_payload.update.update_id, 42);
  assert.equal(payload.client_payload.update.message.text, "/status");
  assert.match(dispatch.init.headers.authorization, /Bearer ghp_dummy/);
});

test("acknowledges the owner instantly", async () => {
  const calls = record();
  await gateway.fetch(post(UPDATE("/status")), ENV, CTX);
  const ack = calls.find((c) => c.url.includes("sendMessage"));
  assert.ok(ack, "no acknowledgement sent");
  assert.match(JSON.parse(ack.init.body).text, /تم استلام/);
});

test("answers callback queries with the same acknowledgement", async () => {
  const calls = record();
  const update = { update_id: 7, callback_query: { id: "q1", data: "mode:B",
    message: { chat: { id: "111222333" } }, from: { id: "111222333" } } };
  await gateway.fetch(post(update), ENV, CTX);
  const ack = calls.find((c) => c.url.includes("answerCallbackQuery"));
  assert.ok(ack);
  assert.equal(JSON.parse(ack.init.body).callback_query_id, "q1");
});

test("returns 502 when GitHub is unreachable so Telegram retries", async () => {
  globalThis.fetch = async (url) =>
    String(url).includes("/dispatches")
      ? new Response("boom", { status: 500 })
      : new Response('{"ok":true}', { status: 200 });
  const res = await gateway.fetch(post(UPDATE("/status")), ENV, CTX);
  assert.equal(res.status, 502);
});
