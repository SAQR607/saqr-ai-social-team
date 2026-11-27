# إعداد تليجرام والبوابة (Phase 4)

الدليل كامل، والخطوات كلها تُنفَّذ مرة واحدة. **لا ترسل أي توكن إلى أي شخص — بما في ذلك إليّ.** أدخله أنت بنفسك في GitHub Secrets.

---

## 1. الحصول على توكن البوت و chat id

1. افتح **@BotFather** في تليجرام ← `/mybots` ← اختر بوتك ← **API Token** ← انسخه.
2. أرسل `/start` إلى بوتك.
3. افتح في المتصفح:
   ```
   https://api.telegram.org/bot<TOKEN>/getUpdates
   ```
   وابحث عن `"chat":{"id": 123456789` — هذا هو **chat id** الخاص بك. هو الرقم الوحيد الذي سيخول على تشغيل المنظمة.

---

## 2. إنشاء PAT لتفعيل GitHub

1. افتح https://github.com/settings/tokens?type=granular
2. **Repository access** ← Only select repositories ← `saqr-ai-social-team`
3. **Permissions** ← Repository permissions:
   - `Contents`: **Read and write**
   - `Actions`: **Read and write**
4. **Generate token** وانسخه.

> هذا المفتاح ضروري لأن GitHub يرفض تشغيل workflows من `repository_dispatch` باستخدام `GITHUB_TOKEN` الداخلي.

---

## 3. إدخال الأسرار (GitHub Secrets)

افتح: **المستودع ← Settings ← Secrets and variables ← Actions ← New repository secret**

| الاسم | القيمة |
|---|---|
| `TELEGRAM_BOT_TOKEN` | توكن البوت من BotFather |
| `TELEGRAM_OWNER_CHAT_ID` | chat id الخاص بك |
| `TELEGRAM_WEBHOOK_SECRET` | نص عشوائي من 20+ حرف (استخدم مدير كلمات المرور) |
| `GH_DISPATCH_PAT` | الـ PAT من الخطوة 2 |

للمفاتيح الأخرى (LLM / Meta / قاعدة البيانات) راجع `docs/GITHUB_SECRETS.md`.

> يمكنك توليد `TELEGRAM_WEBHOOK_SECRET` بأمر واحد:
> ```powershell
> -join ((48..57)+(97..122) | Get-Random -Count 32 | ForEach-Object {[char]$_})
> ```

---

## 4. نشر البوابة (Cloudflare Worker)

البوابة ** ليست نظام وكلاء ** — ~120 سطراً فقط: تتحقق من المالك، ترد فوراً، ثم تحوّل الأمر إلى GitHub Actions.

1. أنشئ حساب Cloudflare مجاني (**بدون بطاقة ائتمان**): https://dash.cloudflare.com/sign-up
2. من مجلد `gateway/`:
   ```powershell
   npm install          # مرة واحدة
   npx wrangler login   # يفتح المتصفح
   npx wrangler secret put WEBHOOK_SECRET     # القيمة نفسها TELEGRAM_WEBHOOK_SECRET
   npx wrangler secret put OWNER_CHAT_ID       # chat id
   npx wrangler secret put BOT_TOKEN           # توكن البوت
   npx wrangler secret put DISPATCH_TOKEN      # الـ PAT
   npm run deploy
   ```
3. سيفتح `wrangler` رابطاً بالشكل `https://saqr-telegram-gateway.<account>.workers.dev`.

### تفعيل Webhook في تليجرام

```powershell
curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<YOUR-WORKER>/&secret_token=<WEBHOOK-SECRET>"
```

النتيجة الصحيحة: `{"ok":true,"result":true}`.

### التحقق

| الاختبار | النتيجة المتوقعة |
|---|---|
| `GET https://<YOUR-WORKER>/` | `saqr-telegram-gateway` |
| أرسل `/start` للبوت من حسابك | رد فوري «⏳ تم استلام الأمر» ثم رد من GitHub Actions خلال دقيقة تقريباً |
| افتح نفس الرابط من حساب آخر | «⛔ غير مصرح لك باستخدام هذا البوت.» |
| أوقف سرّية الـ webhook وأعد الإرسال | البوابة تعيد 403 |

---

## 5. اختبار بدون البوابة (اختياري)

يمكنك تجربة منطق الأوامر نفسه مباشرة على GitHub:

**Actions ← telegram-sync ← Run workflow ← حقل `update`** بالقيمة:

```json
{"update_id":1,"message":{"chat":{"id": <CHAT-ID>},"text":"/status","from":{"id": <CHAT-ID>}}}
```

---

## 6. كيف يعمل المسار الكامل

```
تليجرام ─▶ بوابة Cloudflare ─▶ repository_dispatch ─▶ GitHub Actions
   ▲                                                          │
   └────────────── رد من Actions (عبر Bot API) ◀──────────────┘
```

- **البوابة لا تحتفظ بأي بيانات** — إن سقطت، استعادةها = أمر `npm run deploy`.
- كل أمر يُسجَّل في جدول `telegram_commands` بالمفتاح `update_id` **UNIQUE**،
  لذلك لو أعادت تليجرام الإرسال (بعد 502) **لن يُنفَّذ مرتين أبداً**.
- كل رد يُرسل من GitHub نفسه، فالبوابة لا تحتاج قاعدة بيانات ولا مفاتيح إضافية.

---

## 7. أخطاء شائعة

| المشكلة | الحل |
|---|---|
| `403` من البوابة | `secret_token` لا يطابق `TELEGRAM_WEBHOOK_SECRET` |
| لا شيء يحدث أبداً | `gh api /repos/SAQR607/saqr-ai-social-team/dispatches` بـ PAT — تأكد من `Contents: write` |
| «تم استلام» ولا رد بعدها | افتح آخر تشغيل في **Actions ← telegram-sync** واقرأ السجل |
| `401 Unauthorized` من تليجرام | التوكن غير صحيح أو تم إلغاؤه |
| `DB_AUTH_TOKEN missing` تحذير | طبيعي قبل إعداد Turso — راجع `docs/GITHUB_SECRETS.md` |
