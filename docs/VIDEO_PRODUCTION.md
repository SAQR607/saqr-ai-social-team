# إنتاج الفيديو (المرحلة 7) — تشغيل سحابي فقط

> **قاعدة مطلقة:** لا يوجد أي تنضيد فيديو أو مزج صوت على جهاز المالك. كل ما يتعلق بالفيديو
> يحدث في GitHub Actions فقط. جهاز المالك لتحرير المصادر والمراجعة فقط.

## المسار الكامل

```
Content Calendar → Executive Director → Video Agent (سكربت + ستوري بورد)
    → render_video pipeline → repository_dispatch (video-production)
    → GitHub Actions: تحقق مسبق → تنضيد مشهد بمشهد → تركيب → مزج صوت
    → artifact (90 يوم) + GitHub Release (تخزين دائم)
    → إشعار تيليجرام → مراجعة المالك → QC → جدولة النشر
```

## المحفّزات

| الطريقة | الاستخدام |
|---|---|
| `repository_dispatch` (نوع `video-production`) | آلي: الـ pipeline يرسل الـ job كامل (سكربت + ستوري بورد) |
| `workflow_dispatch` + `content_id` | يعيد تنضيد job محفوظ في `video/jobs/<id>.json` |
| `workflow_dispatch` + `job_json` | اختبار يدوي بـ JSON خام |

لا يوجد أي trigger مجدول أو عند الـ push — التنضيد يحدث فقط عند وجود مهمة فيديو حقيقية.

## خطوات الـ workflow (`.github/workflows/video-production.yml`)

1. **resolve job** — استقبال الـ payload (dispatch > input > ملف محفوظ)، مع تحقق من صيغة `content_id`.
2. **preflight** — `scripts/build_film.py` يتحقق من الـ job (بلا تعليق مولّد AI، 4–7 مشاهد،
   لا تداخل، سرعة قراءة النص على الشاشة ≤ 14 حرف/ث) ويبني `manifest.json`. أي خلل يُفشل هنا
   خلال ثواني قبل استهلاك دقائق التنضيد.
3. **validate (browser)** — `readcheck.mjs` يقيس زمن القراءة فعلياً في Chromium.
4. **render segments** — تنضيد كل مشهد على حدة (`?scene=N`) بدقة 1080×1920 @ 30fps عبر
   lemo-opuscar (ref مثبّت) + FFmpeg 7 ثابت. مشهد ناجح يبقى حتى لو فشل غيره.
5. **assemble** — تركيب المشاهد مع قص نافذة الـ crossfade المكررة، ثم تحقق من عدد الإطارات
   والمدة مقابل الـ manifest (إطار واحد فرق = فشل).
6. **audio** — `scripts/audio.py`:
   - `stems`: موسيقى إجرائية + مؤثرات مشهدية من حقل `sfx` في الـ job (بدون عينات صوتية، بدون TTS).
   - `mix`: مزج + `loudnorm` خطي مرحلتين إلى ‎-20 LUFS / ‎-1.8 dBTP مع نسخ الصورة كما هي.
   - إذا وُجد `voiceover/<content_id>.wav` في الريبو يُدمج التعليق؛ وإلا يخرج الفيديو بموسيقى
     ومؤثرات فقط. الموسيقى مخفّضة ‎-24 dBFS ليتسع مكان لتعليق المالك.
7. **delivery** — ملف الفيديو + job + ستوري بورد + `cues.json` (توقيتات المشاهد لتسجيل التعليق)
   + `SHA256SUMS`.
8. **storage** — artifact لمدة 90 يوماً + **GitHub Release** بتاج `video-<content_id>`
   (التخزين الدائم، لا يُحسب مع حجم نسخة الريبو). يُستخدم `github.token` المدمج — بلا سر جديد.
9. **status + Telegram** — تحديث `qc_json.render` (أفضل جهد، لا يفشل التنفيذ عند غياب الـ DB)
   وإشعار المالك بنجاح/فشل التنفيذ.

## ما يحتاجه المالك ليعمل

- سرّ `GH_DISPATCH_PAT` (إرسال الـ dispatch من الـ pipeline) — موجود في `GITHUB_SECRETS.md`.
- أسرار الـ DB والبوت (`DB_URL`, `DB_AUTH_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_OWNER_CHAT_ID`)
  — نفس أسرار المرحلة 4/5، لا شيء جديد.
- لاحقاً: تسجيل التعليق الصوتي ووضع الملف في `voiceover/<content_id>.wav` ثم إعادة تشغيل
  الـ workflow بنفس `content_id` ليخرج النسخة المُعلَّقة.

## الحدود

- الفيديو ≤ 90 ثانية، 4–7 مشاهد، نص عربي على الشاشة قابل للقراءة.
- `narration` يجب أن يكون `null` — تعليق الصوت يسجّله المالك فقط.
- التكلفة: التنضيد برمجي على CPU (بلا GPU) بطيء بطبيعته؛ راقب استهلاك الـ Actions
  (حدود الخطة المجانية ≈ 2000 دقيقة/شهر) قبل إطلاق تنضيدات كثيرة.
