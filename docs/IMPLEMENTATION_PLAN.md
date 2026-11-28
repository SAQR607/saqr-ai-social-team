# خطة التنفيذ — PHASE 2

تسلسل تنفيذي واحد. كل مرحلة تنتهي بـ **تقرير ميلستون قصير** (ما نُفِّذ، ما اُختبِر، ما يعمل، ما يتبقّى، أي عائق حقيقي).

---

## بنية المستودع المستهدفة

```
saqr-ai-social-team/
├── .env.example  ·  .gitignore  ·  pyproject.toml  ·  requirements.lock
├── .opencode/skills/<28 skill>            # مهارات MIT المختارة
├── gateway/                               # بوابة Cloudflare Worker (TypeScript)
│   ├── src/index.ts  ·  wrangler.toml  ·  package.json
├── saqr_team/
│   ├── config.py            # إعدادات + zoneinfo(Africa/Cairo)
│   ├── db.py                # libSQL/SQLite + schema + migrate
│   ├── log.py               # structured logging (JSON) + mask
│   ├── llm/router.py        # مزوّدات + fallback + Pydantic JSON
│   ├── orchestrator/        # tasks.py, states.py, queue.py, dedupe.py
│   ├── agents/              # executive, facebook, instagram, trend,
│   │                        # editorial, creative, video, analytics
│   ├── platforms/           # base.py, facebook.py, instagram.py
│   ├── qc/                  # quality gate
│   ├── bot/                 # aiogram handlers (يُشغَّل داخل Actions)
│   └── cli.py               # نقطة دخول: python -m saqr_team.cli <cmd>
├── assets/templates/        # قوالب HTML/CSS للجرافيك + design tokens
├── video/                   # workflow + scripts موروثة من المشروع المرجعي
├── tests/                   # pytest (وحدات + تكامل + فشل)
├── docs/                    # كل الوثائق العربية
└── .github/workflows/
    ├── telegram-sync.yml · daily-plan.yml · trend-scan.yml
    ├── publish-queue.yml · analytics.yml · render-video.yml
    ├── creative-graphics.yml · backup-db.yml · ci.yml
```

---

## مراحل التنفيذ

### المرحلة 3 — المستودع والبنية الأساسية
1. `gh repo create SAQR607/saqr-ai-social-team --private` من الحساب الموثّق.
2. الهيكل أعلاه + `pyproject.toml` + قفل اعتمديات + `.env.example` + `.gitignore`.
3. `db.py` (schema كامل) + `log.py` (JSON + mask) + `config.py` (منطقة زمنية صحيحة).
4. `orchestrator/` (طابور + حالات + منع تكرار + checkpoint).
5. `llm/router.py` مع مزوّد واحد + بديل، ووضع `DRY_RUN` للاختبار بلا مفاتيح.
6. `.github/workflows/ci.yml` (pytest + lint) و**تشغيله فعلاً**.
7. `saqr_team/cli.py health` → يطبع حالة DB/LLM/Meta/Telegram.

**الاختبار:** 20+ اختبار وحدة تمر محلياً؛ `cli health` يعمل؛ CI أخضر على GitHub.

### المرحلة 4 — بوابة تليجرام + المركز
1. البوابة `gateway/` + نشرها بـ `wrangler` (يدوياً، مرة واحدة).
2. `bot/` بأوامر + أزرار + FSM + مصادقة طبقتين.
3. `telegram-sync.yml` يستقبل `repository_dispatch`.
4. **اختبار حقيقي:** أوامر فعلية من حساب المالك → استجابة فعلية.

**مطلوب من المالك (مرة واحدة فقط):** توكن البوت + `chat_id` → يُدخلان في Secrets.

### المرحلة 5 — تنظيم الوكلاء
1. المدير التنفيذي بأدواته الحقيقية + سجل `decisions`.
2. وكيل الاتجاهات (RSS + HN + GitHub) وتقييم الفرص.
3. وكيل التحرير + توليد التقويم الأسبوعي.
4. وكيلو Facebook/Instagram بالتكيف المنصوي.
5. الاستوديو الإبداعي (قوالب HTML + Playwright) — **مخرج فعلي PNG**.
6. وكيل التحليلات.
7. تسليمات منظّمة بين الوكلاء عبر `tasks` لا عبر نصوص حرة.

**اختبار:** تشغيل وحدة `daily-plan` محلياً يُنتج 7 عناصر مُتحقَّقاً منها في DB.

### المرحلة 6 — Meta
1. تطبيق Meta + النطاقات + Long-lived token (خطوات عربية في `docs/META_SETUP.md`).
2. `platforms/facebook.py`, `platforms/instagram.py`.
3. وضع اختبار: نشر لصفحة اختبار أو `DRY_RUN` يطبع الطلب.
4. منع التكرار + معالجة أخطاء التصنيف.

### المرحلة 7 — الفيديو
1. استنساخ قالب `render-video.yml` من المشروع المرجعي **دون المساس بالمشروع الأصلي**.
2. توليد سكربت مصري + storyboard + `voiceover_timing.srt`.
3. رِيل اختبار: أبيض/موشن جرافيك، ≤90 ثانية، موسيقى + مؤثرات، **لا narration**.
4. `video/validate.py`: مدة، تسلسل مشاهد، نص عربي، نسبة عرض، صوت، رخص.

**اختبار:** تشغيل فعلي على GitHub Actions وفحص `QA_REPORT.md` + الملف الناتج.

### المرحلة 8 — اختبار E2E + سيناريوهات الفشل
سيناريو ناجح كامل (اتجاه → قرار → تقويم → FB → IG → جرافيك → فيديو → موافقة → نشر → تحليل).
وفشل: مفاتيح ناقصة، توكن Meta غير صالح، حد Meta، فشل مزوّد LLM، انقطاع تليجرام، فشل DB، تكرار نشر، انتهاء مهلة، فشل رندر، استئناف بعد انقطاع.
**لا نشر حقيقي بدون إذن صريح.**

### المرحلة 9 — النشر الإنتاجي
جدولة حقيقية، مراقبة الاستهلاك، نسخ احتياطي، تقرير نشر نهائي.

---

## تقدير استهلاك Actions (من تقرير الفوترة الفعلي)

| البند | د/شهر |
|---|---|
| خطوط أنابيب خفيفة (6× يوم) | ~205 |
| 4 فيديوهات | ~200 |
| CI + نسخ احتياطي | ~40 |
| **الإجمالي** | **≈ 445 من 2,000 (≈22%)** |

بقي 78% من الميزانية للاحتياط — **مع رسم رفض التكلفة: أي استهلاك يتجاوز 1,500 د/شهر يوقف التوسع ويُبلَّغ عنه.**

---

## بوابة الموافقة الإلزامية الوحيدة

يُعرض تقرير الموافقة بعد انتهاء المرحلتين 0–2. كل قرار تقني عادي بعد ذلك يُنفَّذ ويُسجَّل دون استئذان.


---


## حالة التنفيذ (تُحدَّث بعد كل مرحلة)

- **المرحلة 3 — مكتملة:** البنية التحتية (config, logging, DB, طابور, ماكينة الحالات, router, CLI)
  + 28 اختباراً + CI أخضر.
- **المرحلة 4 — مكتملة:** بوابة تليجرام (Cloudflare Worker) + مُعالج الأوامر + workflow
  telegram-sync + دليل `docs/TELEGRAM_SETUP.md`.
- **المرحلة 5 — مكتملة (الكود):**
  - 8 وكلاء وظيفيين في `saqr_team/agents/`: المدير التنفيذي، الاتجاهات والبحث، التحرير،
    فيسبوك، إنستغرام، الاستوديو الإبداعي، الإنتاج المرئي، التحليلات.
  - مخرجات منظمة بـ Pydantic لكل تواصل بين الوكلاء (`agents/schemas.py`).
  - خطوط أنابيب مسجَّلة في `orchestrator/pipelines.py`: trend_scan, daily_plan, produce,
    design, render_video, publish, analytics, director_message.
  - 32 مهارة MIT مثبّتة في `.opencode/skills/` وتُحقن في موجّهات الوكلاء.
  - سلطة المدير التنفيذي مفروضة بالكود، و`/pause` يوقف كل خطوط الأنابيب.
  - رسم PNG حقيقي RTL عبر HTML + Playwright (مُختبَر محلياً وفي CI، بلا أي API مدفوع).
  - فحص مباشر لجمع الاتجاهات: 105 عنصراً → 65 بعد التصفية → 12 مخزّناً في قاعدة البيانات.
- **المرحلة 6 — مكتملة (الكود):**
  - `saqr_team/platforms/graph.py`: عميل Graph API رسمي (بلا SDK خارجي، بلا تسريب توكن).
  - `saqr_team/platforms/publish.py`: نشر فيسبوك (feed/photos) وإنستغرام (container → publish)
    مع ثلاث درجات حماية: الحالة APPROVED/SCHEDULED فقط، مفتاح `dedupe_key` فريد، و`DRY_RUN=1`
    افتراضياً (لا شيء يُرسل حتى يقرر المالك).
  - `saqr_team/platforms/insights.py`: تقرأ مقاييس فقط من أعادتها Meta — ما لا يعود يُسجَّل كناقص.
  - **المتطلبات:** `docs/META_SETUP.md` (خطوات التوكنات) و`docs/GITHUB_SECRETS.md` (كل المفاتيح).
- **الاختبارات:** 74 اختباراً تمر كلها + `ruff` نظيف + CI أخضر (يشمل رسم PNG حقيقي على Linux).
- **المتبقي:** المرحلة 7 (فيديو بـ lemo-opuscar + FFmpeg)، المرحلة 8 (E2E وسيناريوهات الفشل)،
  المرحلة 9 (التشغيل الفعلي: مفتاح LLM + Turso + تفعيل `DRY_RUN=0`).
