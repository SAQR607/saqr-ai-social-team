# بنية النظام — Saqr AI Social Team

> وثيقة تنفيذية تعكس **النظام المُبنى فعلياً**. أي بند هنا له ملف/وحدة في المستودع.
> الأسماء والملفات بالإنجليزية (معرّفات تقنية)، الشرح بالعربية.

---

## 1. نظرة عامة

```
                          ┌─────────────────────────────────────────────┐
                          │              GitHub (PRIVATE)                │
                          │   saqr-ai-social-team  —  الكود + الجدولة    │
                          │                                             │
  ┌──────────┐  webhook   │  ┌───────────────┐    ┌──────────────────┐   │
  │ Telegram │──────────▶│  │   Workflow     │    │   GitHub Actions │   │
  │ (Owner)  │◀──────────│  │   dispatch     │───▶│   (التنفيذ)      │   │
  └──────────┘  reply     │  └───────────────┘    └──────┬───────────┘   │
       │                 │         ▲                     │               │
       │                 │         │                     ▼               │
       │    ┌────────────┴─────────┴───┐          ┌─────────────┐        │
       └───▶│  Cloudflare Worker       │          │  saqr_team  │        │
            │  (بوابة تليجرام ~150 سطر)│          │  (Python)   │        │
            └────────────┬─────────────┘          └──────┬──────┘        │
                         │  قراءة/كتابة                   │               │
                         ▼                               ▼               │
                  ┌──────────────┐                ┌─────────────┐        │
                  │  Turso DB    │◀───────────────│  LLM Router │        │
                  │  (libSQL)    │                │  + مزوّدات   │        │
                  └──────────────┘                └─────────────┘        │
                                                                         │
     ┌────────────────┐   ┌────────────────┐   ┌──────────────────────┐  │
     │  Meta Graph API│   │  RSS / HN / GH │   │  lemo-opuscar + FFmpeg│  │
     │  FB Pages + IG │   │  (اتجاهات)      │   │  (فيديو على Actions) │  │
     └────────────────┘   └────────────────┘   └──────────────────────┘  │
                          └─────────────────────────────────────────────┘
```

**مبدأ واحد حاكم:** *GitHub Actions ليست خادماً دائماً.* كل ما يحتاج استجابة فورية يعيش في البوابة الخفيفة، وكل ما يحتاج وقتاً أو موارد يعيش في Actions، وكل ما يجب أن يبقى بعد انتهاء الـ runner يعيش في قاعدة البيانات.

---

## 2. الوكلاء (8 وكلاء حقيقيون بأدوات حقيقية)

كل وكيل = **`system prompt` + قائمة مهارات + قائمة أدوات (دوال Python) + مخطط مخرجات Pydantic**. لا وكيل «وصفي».

### 2.1 المدير التنفيذي — Chief AI Marketing Officer

- **الملف:** `saqr_team/agents/executive.py`
- **الأدوات:** `read_analytics`, `read_calendar`, `update_calendar`, `assign_task`, `request_revision`, `record_decision`, `change_pillar_mix`, `change_publish_mode`, `initiate_urgent_campaign`, `approve/reject`.
- **المخرجات:** `ExecutiveDecision` (قرار + مبررات + مراجع أداء + تأثير على التقويم).
- **الحدود (مقيدة في الكود لا في النص):** لا دوال شراء، لا تعديل أسرار، لا حذف دائم، لا تغيير هوية العلامة. أي تجاوز → `PermissionError` مسجَّل + إشعار للمالك.
- **يُستدعى:** بعقدة `daily-plan`، وقبل النشر، وبعد التحليلات، وأي أمر مالك من تليجرام.

### 2.2 وكيل Facebook — `agents/facebook.py`
أدوات: `create_post`, `create_photo_post`, `create_reel`, `schedule`, `fetch_insights`, `adapt_from_instagram`.
**ممنوع:** نسخ محتوى إنستغرام كما هو (يُفرض في `qc/` بمقارنة الأطوال والصيغة).

### 2.3 وكيل Instagram — `agents/instagram.py`
أدوات: `create_carousel`, `create_reel`, `create_story`, `hashtags`, `fetch_insights`.

### 2.4 وكيل الاتجاهات — `agents/trend.py`
أدوات: `fetch_rss`, `fetch_hn`, `search_github`, `open_source(url)`, `score_opportunity`.
المخرجات: `TrendOpportunity {title, source_url, published_at, verified: CONFIRMED|RUMOR, relevance, educational_value, content_potential}`.
**قاعدة:** رابط مصدر إلزامي؛ بلا رابط → لا يمر إلى التحرير.

### 2.5 وكيل التحرير — `agents/editorial.py`
أدوات: `upsert_content_item`, `plan_week`, `assign_hook`, `define_platform_adaptation`, `recycle`.

### 2.6 الاستوديو الإبداعي — `agents/creative.py`
أدوات: `render_template(template, vars, size)`, `validate_arabic_text`, `export_png`.
التنفيذ: HTML/CSS + Chromium headless. **بلا API توليد صور.**

### 2.7 وكيل الفيديو — `agents/video.py`
أدوات: `write_concept`, `write_script(egyptian_arabic)`, `storyboard`, `render(mode=style|preview|final)`, `validate(duration, scenes, sfx, music, no_tts)`.
التنفيذ: يستدعي workflow `render-video` بـ `workflow_dispatch` (مرحلة 7).

### 2.8 وكيل التحليلات — `agents/analytics.py`
أدوات: `collect_fb_insights`, `collect_ig_insights`, `weekly_report`, `detect_winning_formats`.
**يُمنع تلقائياً** من اختراع أي مقياس غير متاح من API (المخطط لا يحوي الحقول إلا إذا جاءت من Meta).

---

## 3. دورة حياة المحتوى (التنسيق — `orchestrator/`)

```
IDEA ─▶ RESEARCHED ─▶ PLANNED ─▶ DRAFTING ─▶ DESIGNING ─▶ VIDEO_PRODUCTION*
  │                                                        │
  └────────────────────▶ QUALITY_CHECK ◀──────────────────┘
                              │
                 ┌────────────┴─────────────┐
                 ▼                          ▼
        (Mode C: محتوى حساس)         ( rutin منخفض الخطورة )
        PENDING_APPROVAL ────────▶      APPROVED
                 │  │                        │
            APPROVED│REJECT/REVISE            ▼
                 │  │◀──────────────  SCHEDULED ─▶ PUBLISHED
                 ▼                                │
              APPROVED                            ▼
                                          ANALYZED ─▶ (تغذية راجعة للمدير التنفيذي)
حالات الفشل: FAILED (مع checkpoint) · REJECTED · ARCHIVED
```

- كل عنصر = **`content_id` فريد دائم** + نسخ `content_versions` (لا يُمسَّ تاريخ التعديل).
- **منع التكرار:** `publish_log.dedupe_key = sha1(platform + external_id + scheduled_slot)` بقيد `UNIQUE`.
- **استئناف:** كل مهمة تحمل `checkpoint_json`؛ `retry` يقرأ آخر حالة صالحة ولا يعيد من الصفر.
- الوضع الافتراضي **Mode C (Hybrid)**؛ تبديل من تليجرام `/mode` أو من `settings` في قاعدة البيانات + **موافقة لكل عنصر (`per_post_override`)**.

---

## 4. خط الأنابيب (Pipelines)

| الخط | المُشغِّل | المخرجات |
|---|---|---|
| `trend-scan` (3× يوم) | cron | فرص مُتحقَّق منها في `trends` |
| `daily-plan` (07:00 Cairo) | cron | قرارات المدير التنفيذي + تقويم اليوم في `content_items` |
| `production` (عند الحاجة) | نتيجة موافقة أو `assign_task` | مسودة + جرافيك (وإن كان مناسباً فيديو) |
| `publish-queue` (3× يوم) | cron | منشورات مجدولة/منشورة + `publish_log` |
| `analytics-daily` | cron | مقاييس فعلية + تقرير أسبوعي |
| `render-video` | **dispatch يدوي فقط** | مخرجات الفيديو كـ artifact |
| `telegram-gateway-sync` | من البوابة | تطبيق الأوامر + الردود |

---

## 5. واجهة التليجرام (`gateway/` + `bot/`)

### 5.1 البوابة (Cloudflare Worker — TypeScript، ~150 سطر)
1. يتحقق من `X-Telegram-Bot-Api-Secret-Token`.
2. يتحقق `chat.id === TELEGRAM_OWNER_CHAT_ID` لكل أمر مُصرِّف؛ غير ذلك → ردّ «غير مصرح» + سجل، **بلا كشف بيانات**.
3. أوامر فورية (`/start`, `/help`, `/status`, `/mode`) → يجيب من DB مباشرة.
4. باقي النصوص → صف في `telegram_commands` + `repository_dispatch` إلى GitHub.
5. يعيد `200` دائماً (لا إعادة إرسال من تليجرام).

### 5.2 التنفيذ (aiogram داخل Actions)
`bot/` بـ aiogram 3.x: Router للأوامر + `CallbackQuery` للأزرار + FSM للموافقة/الرفض/طلب التعديل.
يقرأ طابور `telegram_commands`، ينفّذ، يكتب الرد في `telegram_replies`، البوابة يرسله.

### الأوامر

| الأمر | الوظيفة |
|---|---|
| `/start` `/help` | ترحيب + قائمة الأزرار |
| `/status` | حالة الوكلاء + الطابور + آخر أخطاء |
| `/report` | أداء آخر 7 أيام (من بيانات فعلية) |
| `/calendar` | تقويم اليوم/الأسبوع + أزرار تنقّل |
| `/mode A|B|C` | تبديل وضع النشر |
| `/approve <id>` `/reject <id>` `/revise <id> <reason>` | قرارات على عنصر محدد |
| `/pause` `/resume` | إيقاف/استئناف الإنتاج |
| `/trend` | فرص الاتجاهات الحالية |
| `/research <keyword>` | بحث منافسين |
| `/errors` | آخر الأخطاء |

الأزرار (`InlineKeyboard`) تُستخدم في: التقويم، الموافقات، اختيار الوضع، تنقّل العناصر.

---

## 6. التخزين الدائم — مخطط Turso (libSQL)

```sql
settings(key TEXT PK, value TEXT)                    -- mode, pause flag, pillar mix
agents(id, name, status, last_run_at, health)
tasks(id, type, payload_json, status, checkpoint_json, attempts, agent, created_at, updated_at)
content_items(id, pillar, topic, platform, format, objective, hook, body, visual_spec,
              scheduled_at, priority, status, approval, version, source_refs)
content_versions(content_id, version, body, edited_by, created_at)
publish_log(id, content_id, platform, external_id, published_at, dedupe_key UNIQUE, status)
telegram_commands(update_id PK, chat_id, from_user, text, status, result, created_at)
telegram_replies(id, chat_id, text, sent_at)
trends(id, title, source_url, published_at, verified, relevance, score, status)
analytics_daily(platform, content_id, metric, value, collected_at)
decisions(id, agent, decision, justification, refs, created_at)
errors(id, component, message, context_json, resolved, created_at)
```

- محلياً: `file:saqr.db` — نفس SQL، بلا شبكة → اختبارات فورية.
- سحابياً: `libsql://` + توكن.
- نسخ احتياطي أسبوعي: `turso db shell dump` → artifact (مدة الاحتفاظ 7 أيام، ضمن 500 ميجابايت).

---

## 7. الأمان والصلاحيات

| الضابط | التنفيذ |
|---|---|
| مستودع خاص | ✅ عند الإنشاء |
| الأسرار | GitHub Secrets فقط + `::add-mask::` لكل حساس |
| مصادقة تليجرام | `chat.id` في البوابة **و** في aiogram (طبقتان) |
| صلاحية Actions | `permissions: contents: read` (وتُضاف `issues: write` عند الحاجة فقط) |
| سجلات | لا تطبع أسراراً — تنظيف قبل الكتابة |
| حق أقل | كل مفتاح بنطاقه الأضيق فقط (Meta scopes) |
| تحقق المدخلات | Pydantic على كل طرف (تليجرام، Meta، LLM) |
| الودائع | `.env` محجوب، `.env.example` فقط |

**حدود المدير التنفيذي مفروضة في الكود:** لا دوال شراء/حذف/تعدّل هوية.

---

## 8. التعافي من الأخطاء

1. كل مهمة = محاولات ≤ 3 ثم `FAILED` + `checkpoint_json` محفوظ.
2. أخطاء المزوّد → تبديل مزوّد ثم إشعار.
3. أخطاء Meta → تصنيف (401 صلاحية / 429 حد / 400 محتوى) → إنسان تدخل فقط عند 401.
4. `concurrency` يمنع التنفيذ المزدوج؛ `publish_log` يمنع التكرار حتى لو تكرر التنفيذ.
5. `errors` → لوحة `/errors` + إشعار أسبوعي.
6. استئناف بعد انقطاع: إعادة تشغيل المهمة نفسها تكمل من `checkpoint`.

---

## 9. قابلية التوسّع (YouTube Shorts / TikTok لاحقاً)

كل منصة = ملف واحد `saqr_team/platforms/<name>.py` ينفّذ نفس الواجهة:

```python
class PlatformAdapter(Protocol):
    def upload(self, item: ContentItem) -> PublishResult: ...
    def insights(self, external_id: str) -> dict: ...
    def specs(self) -> PlatformSpecs: ...   # الأبعاد، الحدود، الصيغ
```

الوكلاء، الطابور، قاعدة البيانات، والواجهة لا تتغير — يُضاف سجل في `content_items.platform` ووكيل جديد ومهارة جديدة. **لا تنفيذ لأي منهما في الإصدار الأول.**

---

## 10. المخطط الزمني (Workflow Diagram)

```mermaid
flowchart LR
  A[Trend scan] --> B{المدير التنفيذي<br/>يقيّم الفرصة}
  B -- بلا قيمة --> X[ARCHIVED]
  B -- تستحق --> C[التحرير: تقويم + خطاف]
  C --> D[وكيل FB: منشور]
  C --> E[وكيل IG: كاروسيل/ريل]
  D & E --> F[الاستوديو: جرافيك]
  E --> G{فيديو مناسب؟}
  G -- نعم --> H[وكيل الفيديو: سكربت + render]
  H --> F
  G -- لا --> I[فحص الجودة QC]
  F --> I
  I -- مرفوض --> C
  I -- مقبول --> J{الوضع؟}
  J -- B: موافقة كاملة --> K[طلب موافقة تليجرام]
  J -- A: تلقائي --> M
  J -- C: روتيني --> M[جدولة ونشر]
  J -- C: حساس --> K
  K -- وافق --> M
  K -- رفض --> C
  M --> N[Meta Graph API]
  N --> O[جمع التحليلات]
  O --> P[المدير التنفيذي يراجع<br/>+ يسجّل قراراً]
  P --> C
```
