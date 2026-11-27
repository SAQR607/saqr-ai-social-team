# تدقيق الأدوات مفتوحة المصدر — PHASE 1

منهجية التقييم (موحّدة لكل الأدوات): التوفر على GitHub · الرخصة · الاستخدام التجاري · حالة الصيانة · آخر تحديث · التوافق مع البيئة · الاعتمديات · الاستضافة الذاتية · التوافق مع GitHub Actions · الموارد · الاعتماد على API خارجي · حدود المجاني · مخاطر الأمان · جودة التوثيق · القيمة الفعلية للمشروع.

ملاحظة مصطلحات: **مستودع مفتوح المصدر ≠ بنية تحتية مفتوحة = خدمة مستضافة مجانية ≠ خدمة مدفوعة.** كل بند أدناه يُصنَّف في المستويات الثلاثة منفصلة.

---

## المرشحات الإلزامية

### 1. social-media-skills/skills — ✅ ACCEPT (جزئياً: مهارات مختارة فقط)

| البند | النتيجة |
|---|---|
| التوفر | ✅ `github.com/social-media-skills/skills` — 443 نجمة |
| الرخصة | **MIT** (والمهارات MIT صراحةً في ترويسة كل `SKILL.md`) |
| الاستخدام التجاري | ✅ مسموح |
| الصيانة | ✅ آخر دفع 2026-10-15 |
| الشكل | 106 مهارة، كل مهارة = مجلد `SKILL.md` + `references/` — **بنية Agent Skills القياسية** |
| التوافق | ✅ يتوافق مع بنية `~/.config/opencode/skills/` الموجودة فعلاً |

**القيمة الفعلية:** عالية جداً. يوفّر مهارات نصّية جاهزة ومُصنّفة بدقة: `hook-writer`, `caption-writer`, `content-calendar`, `content-pillars`, `facebook-strategy`, `instagram-growth`, `reels-script`, `short-form-video-script`, `infographic-and-data-viz`, `trend-jacking`, `brand-profile`, `writing-style-and-tone`, `content-research-and-sourcing`, `analytics-and-reporting`, `platform-specs-and-validation`, `hashtag-strategy`, `competitor-analysis`, `cross-platform-repurposing` … إلخ.

**القرار: ACCEPT — نسخ ~20 مهارة فقط** إلى `.opencode/skills/` داخل مستودع المشروع. لا تُثبَّت الـ 106.

**ما يُرفض منها:** مهارات أدوات تجارية خارجية (canva, capcut, descript, runway, kling, veo-3, heygen, synthesia, flux, ideogram, nano-banana, suno, luma, opus-clip) — تحتاج حسابات/مدفوعات لا نملكها، وإدخالها يعني اعتماداً على خدمات مدفوعة. كذلك مهارات المنصات خارج النطاق (linkedin, reddit, pinterest, threads, x, youtube, tiktok).

**خطر موثّق:** مهارات `ai-video` / `ai-voiceover` / `ai-image-editing` تفترض APIs توليد مدفوعة — تُستبعد تحديداً لتجنّب خرق قاعدة «لا خدمة مدفوعة إلزامية».

---

### 2. lemomo-ai/lemo-opuscar — ✅ ACCEPT (إعادة استخدام التدفق القائم كما هو)

| البند | النتيجة |
|---|---|
| التوفر | ✅ 21,924 نجمة، آخر دفع 2026-11-26 |
| الرخصة | **مختلطة (ليست MIT بسيطة)** — ملف `LICENSE` بنظام REUSE: |
| ↳ الكود (`core/ tools/ styleboard/ plugin/` وأكواد الديمو) | **MIT** ✅ تجاري مسموح |
| ↳ كل ملفات `.md` (الأدلة + `STYLE.md` + `DEMO.md`) | **CC BY-NC 4.0 — غير تجاري** ⚠️ |
| ↳ الأفلام والبوسترات والصور من الأفلام | CC BY 4.0 |
| ↳ الأصول الطرفية (خطوط، موسيقى، عينات صوت، موديلات) | رخصتها الأصلية — تُحدَّد في `styles/<slug>/demo/CREDITS` |
| صيانة | ✅ نشِطة جداً |
| التوافق | ✅ **مُثبت مسبقاً كمهارة OpenCode** (`~/.config/opencode/skills/lemo-opuscar`) ويعمل |
| الموارد | يتطلب Node ≥20 + Playwright/Chromium + FFmpeg. بدون GPU (SwiftShader). على GitHub Actions: `ubuntu-24.04` |
| الترخيص الاقتصادي | مجاني للاستضافة الذاتية |

**القيمة الفعلية:** هي **خط الإنتاج المرجعي الوحيد**. المشروع القائم `from-user-to-builder` يثبت أنها تعمل فعلاً على GitHub Actions ومخرجاتها سليمة.

**⚠️ قيد ترخيصي حاسم (يُطبَّق فوراً):**
1. **ممنوع نسخ أي ملف `.md` من مستودع lemo-opuscar** إلى مستودعنا (CC BY-NC 4.0 — نشر تجاري لعلامة Saqr7).
2. نُستدعي lemo-opuscar كخطوة `git clone` داخل الـ workflow **ككود MIT فقط** (كما يفعل المشروع القائم بالفعل) — لا نُثبِّت ملفاته داخل مستودعنا.
3. الموسيقى/المؤثرات: تُراجَع `CREDITS` لكل أسلوب قبل الاستخدام، أو نُنتج موسيقاناً بأنفسنا بـ `scripts/music.py` (الطريقة المستخدمة في المشروع القائم).
4. ملفات `.md` الخاصة بنا (STORYBOARD/TREATMENT/DESIGN_SYSTEM) نكتبها نحن أصلاً — المشروع القائم كذلك.

**القرار: ACCEPT.** المرحلة 7 تعتمد على نسخة مثبّتة من ref + رقعة `screenshot-timeout.patch` الموجودة مسبقاً في المشروع المرجعي.

---

### 3. pydantic/pydantic-ai — ⛔ REJECT (لمرحلة الإصدار الأول)

| البند | النتيجة |
|---|---|
| التوفر | ✅ 21,430 نجمة، تطوير يومي فعّال (آخر دفع 2026-11-27) |
| الرخصة | MIT |
| التوافق | ✅ Python 3.12 |

**لماذا يُرفض الآن (برهان تقني لا تفضيل):**
- التدقيق الفعلي الذي نحتاجه = **مخرجات JSON مُتحقَّق منها عبر Pydantic + إعادة محاولة/بديل عند فشل المزوّد**. هذا ~150 سطراً بـ `pydantic` + `httpx`.
- PydanticAI يضيف طبقة تجريد (RunContext/Toolsets/ModelSettings/Depends) وإصداراً يتحرك بسرعة (واجهة `Agent.run` تغيّرت أكثر من مرة بين الإصدارات) واعتمديات إضافية.
- لا نحتاج Realtime voice، ولا embeddings، ولا الواجهات المتعددة.
- شرط المشروع صريح: «لا تستخدم إطاراً معقداً حين يكفي حل بسيط».

**القرار: REJECT.** نبني `llm/router.py` خاصاً بنا: مزوّدات متعددة (OpenAI-compatible) + توجيه حسب المهمة + فشل/بديل + مخرجات Pydantic. **إذا ثبت أثناء التنفيذ أن بناء الـ router يتجاوز 3 مرات المحاولة المعطلة، يُعاد التقييم كخيار OPTIONAL.**

---

### 4. aiogram/aiogram — ✅ ACCEPT

| البند | النتيجة |
|---|---|
| التوفر | ✅ 5,950 نجمة، آخر دفع 2026-11-25 |
| الرخصة | MIT |
| الأطر | ✅ aiogram 3.x: async، Router، `CallbackQuery`، `FSM` (Conversation states)، webhooks و polling |
| الأمان | ✅ `Filter` مركّبة للتحقق من `chat.id` — مصادقة المالك على مستوى الـ handler |

**القرار: ACCEPT.** هو الخيار القياسي لـ Telegram بـ Python، ويغطي كل متطلبات القسم 5 (أوامر + أزرار + حالات + مصادقة + معالجة أخطاء).
**ملاحظة تخفيف الاعتماد:** aiogram يُشغَّل إما (أ) كبوابة Cloudflare لا — بل **داخل GitHub Actions بوضع polling** عند غياب البوابة، أو (ب) كـ `webhook` داخل بيئة Python مستضافة. القرار في `FINAL_TECH_STACK.md`.

---

### 5. cloudflare/agents — ⛔ REJECT (كإطار عمل) / ✅ الفكرة تُبنَى يدوياً خفيفة

| البند | النتيجة |
|---|---|
| التوفر | ✅ 6,161 نجمة، نشِط |
| الرخصة | MIT |
| البنية | يتطلب بنية `agents-sdk` + **Durable Objects** — أي بنية تحتية Cloudflare Managed |
| الميزة | يمنح حالة دائمة + cron + قنوات |

**لماذا يُرفض:** مشروعنا أصله تنفيذ على GitHub Actions. Durable Object = طبقة سلوك ثانٍ وآلية ثانية لحالة النظام. المطلوب من البوابة = استقبال Update، مصادقة، طابور أوامر، إطلاق workflow. هذا **~150 سطراً** في Cloudflare Worker عادي.
لا نبني «نظام وكلاء ثانياً» (نص القسم 9 صراحة).

**القرار: REJECT** للإطار. الفكرة (بوابة خفيفة) تُنفَّذ كـ Worker مكتوب يدوياً.

---

### 6. cloudflare/workerd — ⛔ REJECT (تدخلاً مباشراً) / ✅ مقبول كطبقة تشغيل للبوابة

| البند | النتيجة |
|---|---|
| التوفر | ✅ 9,287 نجمة، Apache-2.0 |
| الدور | محرك تشغيل JavaScript/Wasm الذي يشغّل Cloudflare Workers |

**القرار: لا يُستخدم مباشرة.** لا يمنح ميزة عملية على حل أبسط — يستخدم تلقائياً عبر Workers. التوثيق يذكره للتحقّق من إمكانية الاستضافة الذاتية: `workerd` **قابل للاستضافة الذاتية لكنه يتطلب bazel + رعاية مستمرة** — تكلفة هائلة مقابل قيمة صغيرة. توثيقاً فقط في التقرير، لا تنفيذاً.

---

### 7. FFmpeg/FFmpeg — ✅ ACCEPT (مثبّت بالفعل، سطر الاستنتاج الوحيد مهم)

| البند | النتيجة |
|---|---|
| الرخصة | **LGPL 2.1+ / GPL 2** حسب التكوين — حزمة `Essentials` القياسية تُبنى بـ **GPL** (تفعيل `--enable-gpl`) |
| الاستخدام المطلوب هنا | تحويل/دمج/تطبيع صوت + تحويل صيغ + فحص | 
| الترخيص الصحيح | GPL يفرض: نشر الكود المعدَّل لـ FFmpeg. **نحن لا نعدّل FFmpeg**، ونوزّع ناتجه (فيديو) — لا ينشئ التزام نشر كودنا. تجنب فقط `--enable-nonfree` |

**القرار: ACCEPT.** FFmpeg 9.0.2 متوفر محلياً بالفعل، ويرتَّب داخل الـ runner في workflow المشروع المرجعي. استُُخدم للـ mixing (موسيقى/مؤثرات/تطبيع LUFS) والتحويل.

---

## بحث إضافي (فقط لما لم يغطِه المرشحون)

### 8. واجهة التحكم في تليجرام على مدار الساعة — المشكلة الحقيقية

GitHub Actions **ليست خادماً دائماً** (نص صريح في القسم 9). التقييم:

| الخيار | التكلفة الفعلية | الحكم |
|---|---|---|
| **A. Polling من Actions كل 10 دقائق** | 6 × 24 × 30 = **4,320 تشغيل/شهر** ≈ تفوق ميزانية `GitHub Free` ($12 ≈ 2000 دقيقة Linux) فور الأسبوع الأول | ⛔ غير قابل للاستمرار |
| **B. بوابة Cloudflare Worker** | Workers Free: **100,000 طلب/يوم**، بدون بطاقة ائتمان. الاستجابة فورية | ✅ مقبول كطرف تواصل |
| **C. هجين (المختار)** | البوابة تستقبل Update، تتحقق من المالك، تكتب إلى قاعدة البيانات، وتُطلق GHA عبر `repository_dispatch`. GHA يعمل عند الطلب فقط | ✅ **ACCEPT** |

⚠️ **التزام توثيقي:** Cloudflare خدمة مستضافة مجانية — ليست مفتوحة المصدر ذاتي الاستضافة. يُسجَّل كـ **اعتماد على مزوّد** مع خطة استبدال (تحويل البوابة إلى خدمة Python ذاتية الاستضافة بنفس عقد `/webhook`).

### 9. التخزين الدائم (المرحلة 12) — مرشح واحد بعد التقييم

| الخيار | مجاني بدون بطاقة | مفتوح المصدر | يقرأه Worker | يقرأه Python/GHA | الحكم |
|---|---|---|---|---|---|
| Git commits كـ DB | ✅ | ✅ | ✅ | ✅ | ⛔ مرفوض صراحةً في القسم 12 |
| **Turso / libSQL** | ✅ **5 جيجابايت، 100 قاعدة، 500 مليون قراءة، 10 مليون كتابة/شهر** | ✅ libSQL **MIT** (fork لـ SQLite)، قابل للاستضافة الذاتية عبر `turso dev` و `sqld` | ✅ عبر HTTP | ✅ `libsql` client | ✅ **ACCEPT** |
| Supabase | ✅ | ✅ (Apache-2.0) | ✅ | ✅ | اختيار ثانٍ مقبول — postgres أثقل من اللازم |
| Cloudflare D1 | ✅ 5 جيجا/5 مليون قراءة يومياً | محرك مفتوح ضمن Workers | ✅ | ⚠️ عبر REST API فقط | بديل |
| Neon | ✅ | Apache-2.0 (العميل) | ✅ | ✅ | بديل |

**القرار: Turso (libSQL).** مبرر مزدوج: (1) SQL واحد يعمل **محلياً بملف SQLite للاختبارات** ونفسه عبر libSQL في السحابة — لا فرق بين بيئة التطوير والإنتاج، (2) قراءة/كتابة من البوابة ومن Actions بنفس البروتوكول.

### 10. البحث عن اتجاهات (Trend Research) — بلا مفاتيح مدفوعة

- ✅ **RSS/Atom** (`feedparser`) — TechCrunch, The Verge, VentureBeat, arXiv, Google AI Blog, n8n blog, Python Weekly
- ✅ **GitHub Search + REST API** — إعلانات الـ Open source الجديدة (بدون مفتاح لحدود منخفضة، أو `GITHUB_TOKEN` مدمج أصلاً)
- ✅ **Hacker News Algolia API** — `hn.algolia.com/api/v1` مجاني بلا مفتاح
- ⛔ **لا** Tavily/Brave/Serper كاعتماد إلزامي (تفرض حدوداً مجانية أو بطاقة)

**القرار: ACCEPT** هذا المزيج + تحقّق إلزامي من المصدر الأصلي قبل أي اعتماد على خبر.

### 11. توليد الصور (Creative Studio) — بلا API توليد مدفوع

| الخيار | الحكم |
|---|---|
| API صور مدفوعة (DALL·E/Midjourney/Replicate) | ⛔ ينتهك قاعدة «لا خدمة مدفوعة إلزامية» |
| **HTML/CSS + Playwright screenshot** | ✅ **ACCEPT** — نفس تقنية lemo-opuscar بالضبط؛ تدعم RTL والعربية بامتياز، قابلة للتصميم (design tokens)، حتمية 100%، مجانية، تعمل على GitHub Actions |
| Pillow مباشرة | ⛔ لا يصلح لنص عربي منسق |

**قرار:** نظام قوالب Saqr7 بـ HTML/CSS + Chromium headless على الـ runner.

---

## ملخص القرارات

| # | الأداة | القرار |
|---|---|---|
| 1 | social-media-skills/skills | **ACCEPT** — ~20 مهارة مختارة (MIT) |
| 2 | lemo-opuscar | **ACCEPT** — كود MIT فقط، ملفات `.md` الخاصة بهم CC BY-NC ممنوع نسخها |
| 3 | pydantic-ai | **REJECT** — بناء router خاص أبسط |
| 4 | aiogram 3.x | **ACCEPT** |
| 5 | cloudflare/agents | **REJECT** كإطار |
| 6 | cloudflare/workerd | **REJECT** تدخلاً مباشراً |
| 7 | FFmpeg | **ACCEPT** (مثبّت مسبقاً) |
| 8 | Cloudflare Workers (بوابة) | **ACCEPT** مع توثيق الاعتماد |
| 9 | Turso / libSQL | **ACCEPT** |
| 10 | RSS + HN + GitHub API (بحث الاتجاهات) | **ACCEPT** |
| 11 | HTML/CSS + Playwright (الجرافيك) | **ACCEPT** |
| 12 | YouTube Shorts / TikTok | **DEFERRED** — بنية adapter فقط |

### التحقق من المصادر (فحص مباشر — ليس ادعاءً)

كل رقم في هذا المستند نُقِر من مصدر حيّ أثناء المرحلة 1:
- `api.github.com/repos/...` → النجوم، الرخصة `spdx_id`، `pushed_at`
- `docs.github.com/.../billing-for-github-actions` → GitHub Free = **$12 شهرياً ≈ 2000 دقيقة Linux @ $0.006/د**، 500 ميجابايت artifacts، 10 جيجا cache/مستودع، **الاستخدام يتوقف فور نفاد الحد بدون بطاقة**
- `turso.tech/pricing` → Free: 100 DB / 5 جيجا / 500 مليون قراءة / 10 مليون كتابة، «no credit card»
- `developers.cloudflare.com/d1/platform/pricing` → Workers/D1 Free: 5 مليون قراءة و100 ألف كتابة يومياً و5 جيجا
- `ai.google.dev/gemini-api/docs/rate-limits` → تدرّج مجاني في Google AI Studio بمفاتيح لكل مشروع
- `raw.githubusercontent.com/.../lemo-opuscar/LICENSE` → تقسيم MIT / CC BY-NC 4.0 / CC BY 4.0

> **لم يُتحقَّق منه (محدودية أداة البحث المتاحة في هذه الجلسة):** صفحة تسعير Groq (404) وتسعير OpenRouter المفصّل. التوجيه يبقى قابلاً للتبديل بالمزوّد المتوفر، والتوثيق التفصيلي يُنقل إلى `FINAL_TECH_STACK.md` بعد إضافة المفاتيح.
