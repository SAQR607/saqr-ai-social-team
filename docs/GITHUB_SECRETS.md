# أسرار GitHub (GitHub Secrets) — المرجع الكامل

كل مفتاح يُدخل مرة واحدة من:
**المستودع ← Settings ← Secrets and variables ← Actions ← New repository secret**

لا تكتب أي مفتاح في الكود، ولا في ملف `.env` مرفوع، ولا في سجل المحادثات.

---

## 1. الإلزامية لتشغيل النظام

| الاسم | من أين تحصل عليه | ملاحظات |
|---|---|---|
| `LLM_PROVIDERS` | `groq,cloudflare` | مزوّدان فقط: Groq أساسي + Cloudflare ثانوي |
| `LLM_GROQ_API_KEY` | https://console.groq.com/keys (مجاني) | أضف `LLM_GROQ_MODEL` أيضاً (الافتراضي `openai/gpt-oss-120b` — نماذج Llama صارت حصراً للشركات) |
| `LLM_CLOUDFLARE_ACCOUNT_ID` | لوحة Cloudflare ← Workers AI | الباقي من `docs/LLM_PROVIDER_SETUP.md` |
| `LLM_CLOUDFLARE_API_TOKEN` | بوابة Cloudflare (صلاحية Workers AI فقط) | لا يُسمح بخطة مدفوعة إطلاقاً |
| `DB_URL` | قاعدة بيانات Turso (انظر §5) | بدونها يبدأ كل تشغيل في قاعدة مؤقتة |
| `DB_AUTH_TOKEN` | Turso | بدونها تضيع الموافقات بين التشغيلات |
| `TELEGRAM_BOT_TOKEN` | @BotFather | راجع `docs/TELEGRAM_SETUP.md` |
| `TELEGRAM_OWNER_CHAT_ID` | `getUpdates` | **الرقم الوحيد المصرّح له** |
| `TELEGRAM_WEBHOOK_SECRET` | نص عشوائي 32 حرفاً | يحمي بوابة Cloudflare |
| `GH_DISPATCH_PAT` | GitHub fine-grained token | `Contents: write` + `Actions: write` |

## 2. النشر على Meta (المرحلة 6)

| الاسم | القيمة |
|---|---|
| `META_APP_ID` / `META_APP_SECRET` | تطبيق Meta Developer |
| `FB_PAGE_ID` | معرّف الصفحة |
| `FB_PAGE_ACCESS_TOKEN` | Page Access Token دائم (long-lived) |
| `IG_USER_ID` | معرّف حساب إنستغرام Professional |
| `IG_ACCESS_TOKEN` | User Access Token بصلاحية `instagram_basic` + `instagram_content_publish` |
| `META_API_VERSION` | `v23.0` (الافتراضي) |

> تفاصيل الحصول عليها خطوة بخطوة: `docs/META_SETUP.md`.

## 3. سلوك النشر

| الاسم | الافتراضي | المعنى |
|---|---|---|
| `PUBLISH_MODE` | `C` | A تلقائي · B موافقة كاملة · C هجين |
| `DRY_RUN` | `1` | **لا يُرسل شيء إلى Meta** — يسجّل فقط. `0` = تشغيل حقيقي |
| `MEDIA_BASE_URL` | فارغ | رابط عام لحُرْف/فيديو إنستغرام (إلزامي لإنستغرام) |

## 4. ميزانية GitHub Actions

- الحد المجاني ≈ **2,000 دقيقة لينكس/شهر** ($12).
- التقدير الحالي ≈ **445 دقيقة/شهر (22%)**.
- التنبيه: أي استهلاك يتجاوز **1,500 دقيقة/شهر** يوقف التوسّع ويُبلَّغ عنه في تقرير أسبوعي.

## 5. قاعدة البيانات الدائمة (Turso)

1. حساب مجاني على https://turso.tech (بدون بطاقة) ← Create database (مقرّب أوروبا/أمريكا).
2. `turso db tokens create <db>` ← يعطي `DB_AUTH_TOKEN`.
3. `DB_URL = libsql://<db>-<org>.turso.io`.
4. محلياً تبقى `DB_URL=file:saqr.db` (نفس SQL تماماً).

بدون Turso: كل تشغيل GitHub يبدأ بقاعدة فارغة، فتختفي الموافقات وسجل المحتوى بين الجولات.

## 6. قواعد حديدية

- لا تُطبع قيمة أي سر في السجلات (الـ logger يُخفيها تلقائياً).
- إلغاء سر = حذفه وإنشاؤه من جديد.
- الاختبارات لا تحتاج أي سر: تستخدم قواعد بيانات ملفية وشبكة وهمية.
