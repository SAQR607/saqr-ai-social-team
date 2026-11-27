# المكدس التقني النهائي — PHASE 1

القاعدة الحاكمة: **أقل عدد ممكن من الاعتمديات الذي يسلّم النظام كاملاً.** كل بند أدناه له سبب تقني واحد على الأقل، وكل بند مرفوض له سبب موثّق في `OPEN_SOURCE_TOOL_AUDIT.md`.

---

## 1. النواة

| الطبقة | الاختيار | مبرر الاختيار |
|---|---|---|
| اللغة | **Python 3.12** | متوفر في البيئة، مكتبات Meta/Telegram/SQLite ناضجة، نفس لغة المشروع المرجعي للفيديو |
| التحقق | **pydantic v2** | مخرجات مُتحقَّق منها لكل وكيل؛ يعمل مع أي مزوّد LLM |
| HTTP | **httpx** | متوافق async، يُستخدم لكل استدعاءات LLM/Meta/Trend |
| حزم إضافية | `feedparser` (RSS), `aiogram` (تليجرام), `libsql` (قاعدة البيانات), `playwright` (صور وفيديو على الـ runner), `pillow` | لا شيء غيرها |

**لا يوجد:** Flask/FastAPI، Celery، Redis، Docker، Kubernetes، LangChain، LangGraph، AutoGen، PydanticAI.

---

## 2. نظام الوكلاء — بناء داخلي خفيف

```
saqr_team/
  llm/router.py        # مزوّدات متعددة + توجيه حسب المهمة + فشل/بديل + JSON schema → Pydantic
  agents/              # 8 وكلاء: كل واحد = system prompt + مهارات + أدوات + مخطط مخرجات
  orchestrator/        # طابور المهام، الحالات (IDEA→PUBLISHED)، تسليمات منظمة، منع التكرار
```

- **الوكلاء يتبادلون بيانات JSON مُعرَّفة** لا محادثات حرة (القسم 11).
- كل وكيل = دالة Python واحدة + مخطط Pydantic + قائمة أدوات. لا إطار فوق ذلك.

### المزوّدات (توجيه قابل للتبديل، مفتاح لكل مزوّد في GitHub Secrets)

| الأولوية | المزوّد | النوع | ملاحظة |
|---|---|---|---|
| 1 | **Google Gemini API (AI Studio)** | مجاني بدون بطاقة | يتحمّل العربية جيداً؛ حدود لكل مشروع |
| 2 | **OpenRouter** | مجاني/مدفوع حسب المفتاح | مرونة تبديل النماذج |
| 3 | **أي endpoint متوافق مع OpenAI** | إعدادي | يشمل استضافة ذاتية لاحقاً |

سلوك الفشل: محاولة → (3 مرات كحد أعلى) → مزوّد بديل → حفظ حالة المهمة → سجل خطأ → إشعار تليجرام. **لا حلقات محاولة غير منتهية.**

> ⚠️ **معلومة يجب إعلام المالك بها:** النظام لا يعمل بدون مفتاح LLM واحد على الأقل. جميع المفاتيح تُدخل عبر **GitHub Secrets** ولا تُرفق أبداً في الكود.

---

## 3. واجهة تليجرام + البنية السحابية

### القرار: هجين (الخيار C)

```
Telegram ──webhook──▶ Cloudflare Worker (Python-free, TS مكتوب يدوياً، ~150 سطر)
                        │  1) يتحقق من TELEGRAM_OWNER_CHAT_ID
                        │  2) أوامر سريعة (start/status/help/mode) يجيب عليها فوراً
                        │  3) غير ذلك → يكتب سطر في قاعدة البيانات (command queue)
                        │  4) يستدعي GitHub API: repository_dispatch / workflow_dispatch
                        ▼
                 GitHub Actions  ── ينفذ العمل الثقيل (وكلاء، تصميم، فيديو، نشر، تحليلات)
                        │
                        └─▶ إرجاع النتيجة إلى DB ──▶ Worker يرسلها لـ Telegram
```

**لماذا لا Polling من Actions:** حساب مباشر — تليجرام كل 10 دقائق = 4,320 تشغيل/شهر مقابل `GitHub Free` ≈ 2,000 دقيقة Linux فقط. تجاوز فوري للميزانية.
**لماذا ليس Cloudflare Agents SDK:** لا نحتاج Durable Objects؛ Worker عادي يكفي ويكفي شرط «لا نظام وكلاء ثانياً».

**خطة بديلة (OPTIONAL):** إن تعذّر نشر البوابة، `workflow_dispatch` لسير عمل `telegram-poll` بتردد 15 دقيقة للاستجابات غير الحرجة. موجود في المخطط منذ اليوم الأول.

### إصدار البوابة
- **بدون بطاقة ائتمان** (Workers Free: 100,000 طلب/يوم).
- ⚠️ **اعتماد موثّق:** Cloudflare خدمة مستضافة — ليست ذاتية الاستضافة. بديل موثّق: تشغيل نفس الـ Worker كـ FastAPI صغيرة على أي استضافة Python.

---

## 4. التخزين الدائم

**Turso (libSQL)** — رخصة MIT، مجاني: 100 قاعدة / 5 جيجابايت / 500 مليون قراءة / 10 مليون كتابة شهرياً / **بدون بطاقة**.

- محلياً: ملف SQLite (`saqr.db`) **بنفس SQL تماماً** → اختبارات محلية سريعة بلا شبكة.
- سحابياً: libSQL HTTP → يقرأه الـ Worker ويقرأه GitHub Actions.
- الاستضافة الذاتية متاحة لاحقاً عبر `sqld` (مخزن `tursodatabase/libsql`).

**الجداول الأساسية:** `agents`, `tasks`, `content_items`, `content_versions`, `approvals`, `publish_log`, `telegram_commands`, `trends`, `analytics_daily`, `decisions`, `errors`, `state_checkpoints`.

- **منع التكرار:** قيد `UNIQUE(platform, external_id)` + حقل `dedupe_key` على `publish_log`.
- **استئناف المهمة:** كل مهمة تحمل `checkpoint_json` — الإعادة تبدأ من آخر حالة صالحة.
- **النسخ الاحتياطي:** `turso db shell dump` أسبوعياً كـ artifact (ضمن 500 ميجابايت).

---

## 5. جدولة GitHub Actions

| نوع | Workflow | الترigger | التكلفة/شهر (تقدير) |
|---|---|---|---|
| خفيف | `telegram-gateway-sync` | repository_dispatch من البوابة | ~40 د |
| خفيف | `daily-plan` (07:00 Cairo) | cron | ~60 د |
| خفيف | `trend-scan` (3× يوم) | cron | ~30 د |
| خفيف | `publish-queue` (3× يوم) | cron | ~30 د |
| خفيف | `analytics-daily` (1× يوم) | cron | ~40 د |
| ثقيل | `render-video` | **workflow_dispatch فقط** | ~50 د × كل فيديو |
| ثقيل | `creative-graphics` | عند الحاجة | ~10 د لكل طلب |
| احتياطي | `backup-db` (أسبوعي) | cron | ~5 د |
| | | **الإجمالي (بدون فيديو)** | **≈ 205 د ≈ 10% من الميزانية** |
| | | **+ 4 فيديوهات شهرياً** | **≈ 405 د ≈ 20%** |

**ضوابط إلزامية:** `concurrency` لكل workflow · `timeout-minutes` · `retry` (3) · `retention-days` قصيرة (style 3 / preview 7 / final 14) · `workflow_dispatch` لكل شيء ثقيل · مراقبة الاستهلاك عبر `gh api /repos/{o}/{r}/actions/runs`.

**المنطقة الزمنية:** كل الـ cron مكتوبة بـ UTC مع `TZ=Africa/Cairo` محدداً داخل job + تحويل صريح. **التناوب الصيفي في مصر أُلغي عام 2024** → ثابت +02:00، لكن الكود يحسب من `zoneinfo` لا من ثابت مكتوب.

---

## 6. Meta (Facebook + Instagram)

- **مكتبة رسمية واحدة:** Graph API HTTPS مباشرة عبر `httpx` — لا SDK رسمي من Meta لـ Python (لا يوجد رسمي)، ولا حاجة لـ `facebook-sdk` غير المحدَّث.
- Facebook: `POST /{page-id}/feed` و `/photos` (بوابات موثّقة).
- Instagram (Business/Creator مربوط بالصفحة): دورة Content Publishing API — `/media` (IMAGE/CAROUSEL/REELS/VIDEO) → `/media_publish` → استعلام الحالة.
- النطاقات: `pages_manage_posts`, `pages_read_engagement`, `instagram_basic`, `instagram_content_publish`, `business_management` + توثيق التطبيق (App Review) عند الإنتاج.
- البوابة/المفاتيح: **GitHub Secrets فقط**.

⚠️ يتطلب من المالك: إنشاء Meta App + تفعيل الصلاحيات + Long-lived token + ربط IG بالصفحة (موجود مسبقاً). خطوات موثقة في دليل Meta العربي.

---

## 7. خط إنتاج الفيديو (إعادة استخدام مثبتة)

**النموذج:** نفس بنية المشروع المرجعي — **لا شيء يُعاد بناؤه.**

- `lemo-opuscar` @ ref مثبّت + رقعة `screenshot-timeout.patch` — يُستدعى بـ `git clone` داخل الـ workflow (كود MIT فقط، **لا نسخ من ملفات `.md`** — CC BY-NC 4.0).
- `ubuntu-24.04` (بدون GPU، SwiftShader) · FFmpeg static 7+ · **بدون narration** + موسيقى + مؤutherات + `voiceover_timing.srt`.
- أوضاع: `style` → `preview` (بوابة موافقة) → `final`.
- المخرجات: 9:16 1080×1920 + نسخة 1:1 عند الإمكان.

**الاختبار الإلزامي للمرحلة 7:** رِيل واحد بلهجة مصرية، أبيض/موشن جرافيك، بلا تعليق صوتي، مع SRT.

---

## 8. الرسومات (Creative Studio)

HTML/CSS + Chromium headless (Playwright) — **نفس المدخل الذي يستخدمه lemo-opuscar**، بالضبط:

- يدعم RTL والعربي بجودة حقيقية (وليس PIL).
- قوالب Saqr7 بـ `design/tokens` (ألوان/خطوط/شبكة 96).
- حتمية 100% — لا API توليد صور ولا تكلفة.
- خرج 1080×1080 (منشور) و 1080×1920 (كاروسيل/ستوري).

---

## 9. جمع الاتجاهات (Trend Intelligence)

بلا أي مفتاح مدفوع:
1. **RSS/Atom** عبر `feedparser` (~12 مصدرًا: Google AI Blog, TechCrunch AI, The Verge, VentureBeat, arXiv cs.AI, n8n blog, Python Weekly, GitHub Blog)
2. **Hacker News Algolia API** (بلا مفتاح)
3. **GitHub Search API** (عبر `GITHUB_TOKEN` الموجود أصلاً في Actions)
4. تحقّق إلزامي: فتح المصدر الأصلي + تسجيل الرابط + تاريخ النشر + تصنيف «مؤكد / شائعات» قبل أي نشر.

---

## 10. الجودة والأمان

- بوابة جودة `qc/` قبل النشر: دقة، لغة، تطابق العلامة، تكرار (تشابه نصي)، روابط، رخص، تكييف المنصة.
- صلاحية `permissions: contents: read` افتراضياً في كل workflow (least privilege).
- `.env.example` فقط في الكود؛ `.env` في `.gitignore`؛ لا سجل يطبع أسراراً (`mask` على كل `::add-mask::`).
- مستودع **خاص** بالكامل.

---

## 11. مرفوض صراحةً

`pydantic-ai` · `cloudflare/agents` SDK · `workerd` مباشر · `docker` (غير متوفر أصلاً) · LangChain/LangGraph/AutoGen · API توليد صور/فيديو مدفوعة · `facebook-sdk` القديم · Tavily/Brave كاعتماد إلزامي · Git كقاعدة بيانات · Polling عالي التردد من Actions · مهارات أدوات باهظة من `social-media-skills`.
