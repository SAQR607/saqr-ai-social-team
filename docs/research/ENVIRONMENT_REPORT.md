# تقرير بيئة التطوير — PHASE 0

تاريخ الفحص: 2026-11-27
مجلد العمل: `E:\teach\from user to builder\SocialMedia\Team` (فارغ، ليس مستودع git)

## 1. أدوات التطوير المتوفرة

| الأداة | الحالة | ملاحظات |
|---|---|---|
| Windows 10 Pro x64 | متوفر | 8 GB RAM — غير كافي للرندر المحلي الكبير |
| Git 2.54.0 | متوفر | — |
| GitHub CLI (`gh`) | متوفر | **مسجّل الدخول بالحساب `SAQR607`** بنطاقات `repo, workflow, gist, read:org` |
| Python 3.12.10 | متوفر | — |
| Node.js v24.15.0 | متوفر | — |
| FFmpeg 9.0.2 (static build) | متوفر محلياً | المسار: `C:\Users\SAQR7\AppData\Local\Programs\ffmpeg\ffmpeg-9.0.2-essentials_build\bin` |
| Docker | **غير متوفر** | لا يمكن اعتماد حاويات محلياً |
| `opencode` CLI | غير موجود على PATH | لا يمكن قراءة رقم الإصدار؛ البيئة تعمل داخل OpenCode نفسه |
| PowerShell ExecutionPolicy | يمنع `npx.ps1` | يجب استخدام `npx.cmd` أو python مباشرة |

## 2. إعداد OpenCode

- المجلد: `C:\Users\SAQR7\.config\opencode\`
- الملف: `opencode.json` (يحوي MCP خاص بـ Meta Ads مع OAuth، وصلاحية `meta_ads_*` **مرفوضة** — أيلاوية داعمة لقرار عدم الاعتماد عليها)
- `skills/` يحوي مهارة مثبّتة: **`lemo-opuscar`** ✅ (تُستخدم لإنتاج الفيديو)
- `agents/` يحوي: `meta-ads.md`
- Plugins: `@dietrichgebert/ponytail`
- MCP مفعّل: `context7` (توثيق المكتبات)

## 3. ملف مرجع المنافسين (مُدخل إلزامي)

✅ موجود فعلياً:

`E:\teach\from user to builder\SocialMedia\قائمة_صناع_محتوى_الذكاء_الاصطناعي_والتعليم_التقني.md`

- الحجم: 14,278 بايت — ترميز UTF-8
- المحتوى: قائمة مُعلّمة بـ 8+ صنّاع محتوى (Arabian AI School، Hossamudin Hassan/ePreneurs، Mohamed Abdou AI، Raouf AI، Salman AlFares، Tarek Badr، Python Arabic Community، Yehia Tech) مع روابطهم ومنصاتهم وتمايزهم.
- قُرئ في المرحلة 0 وسيُحلَّل في `AGENT_SKILLS_AUDIT.md`.

## 4. سير عمل الفيديو القائم (مهم — يُعاد استخدامه)

المشروع المرجعي **غير معدوم وغير مُغيّر**:

`E:\teach\from user to builder\SocialMedia\Videos\from-user-to-builder`

### ما وُجد
- مستودع git محلي `.git` + `.github/workflows/render-video.yml`
- **الرندر يتم كله على GitHub Actions** (manual dispatch فقط، لا رندر محلي) — وهذا بالضبط ما يحتاجه المشروع
- يعتمد على **`lemomo-ai/lemo-opuscar`** بـ ref مثبّت `3a7132b996be0241c1ea0ab180d519f06e6f10b6` + رقعة `scripts/patches/screenshot-timeout.patch`
- FFmpeg static 7+ يُنزَّل داخل الـ runner (لا يعتمد على حزمة النظام)
- Runner: `ubuntu-24.04` (4 CPU / 16 GB / بدون GPU، رندر برمجي SwiftShader)، `timeout-minutes: 340`
- الأوضاع: `style` (صور مفتاحية) / `preview` (540×960 @15fps — بوابة موافقة) / `final` (1080×1920 @30fps + audio stems)
- الأدلة: `STORYBOARD.md`, `TREATMENT.md`, `DESIGN_SYSTEM.md`, `ON_SCREEN_TEXTS.md`, `AUDIT_REPORT.md`
- سكربتات صوت جاهزة: `scripts/music.py`, `scripts/mix.py`, `scripts/finalize.py`
- اختبارات: `python -m unittest` (timeline, Arabic reading pace, text bounds) + `node tests/smoke_scenes.mjs` + `readcheck.mjs`
- نموذج قراءة عربي: `حروف غير مفصولة × 14 cps + 0.6 s`

### مخرجات مرجعية سليمة موثّقة
`out/smoke/delivery/` تحتوي:
`final_video.mp4` (6.4 MB), `final_video_no_vo.mp4` (5.1 MB), `final_video_silent.mp4`, `music.wav`, `sfx.wav`, `poster.jpg`, `scene_contact_sheet.jpg`, `render_manifest.json`, `QA_REPORT.md`, `checksums.sha256`, `voiceover_script.md`, `voiceover_timing.srt`

> **استنتاج:** تدفق «فيديو بدون تعليق صوتي + موسيقى + مؤثرات + توقيت تعليق صوتي (SRT)» **مُنجز ومُختبر مسبقاً**. المرحلة 7 يجب أن تعيد استخدام هذا النمط لا أن تعيد بناءه.

## 5. القيود المستنتجة

1. **GitHub Actions هو بيئة التنفيذ الوحيدة المضمونة** (لا Docker، RAM محدود، لا GPU محلي).
2. **الميزانية المجانية: $12 شهرياً ≈ 2000 دقيقة Linux** + 500 ميجابايت تخزين artifacts + 10 جيجا كاش لكل مستودع. بدون بطاقة ائتمان، يُوقف الاستخدام فور نفاد الحد. → يجب فصل المهام الخفيفة عن الثقيلة صراحةً.
3. **لا يمكن عمل polling لكل تليجرام عبر Actions بتردد عالٍ** (التكلفة تفوق الميزانية فوراً) → يلزم بوابة خفيفة (Cloudflare Workers مجاني بدون بطاقة).
4. صلاحية GitHub جاهزة لإنشاء مستودع خاص والنشر (`repo`, `workflow`).
