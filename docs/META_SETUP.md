# إعداد Meta (Facebook Pages + إنستغرام) — المرحلة 6

النشر يمر **بالـ Graph API الرسمي فقط**. الخطوات مرة واحدة، وبلا أي خدمة مدفوعة.

> ⚠️ `DRY_RUN=1` هو الافتراضي: بعد هذا الدليل **لن يُنشر شيء فعلياً** حتى تغيّره إلى `0`.

---

## 1. تطبيق Meta Developer

1. https://developers.facebook.com ← **Create App** ← نوع **Business**.
2. سجّل **App ID** و **App Secret** في:
   `META_APP_ID` / `META_APP_SECRET`.

## 2. صلاحيات تطبيق Meta Graph API

من **App Review → Permissions and Features** أضف:

- `pages_manage_posts` (نشر)
- `pages_read_engagement` (قراءة الصفحة والتحليلات)
- `instagram_basic` + `instagram_content_publish` (نشر إنستغرام)
- `insights` (مقاييس الأداء)

> في وضع Development تكفي صلاحيات صفحة أنت مديرها — لا حاجة لمراجعة Meta للنشر على صفحتك.

## 3. ربط الصفحة (Facebook)

1. من Graph API Explorer (نفس التطبيق) ← اختر **Page** من القائمة المنسدلة ← **Generate Access Token**.
2. حوّله إلى **long-lived token** (يفتح 60 يوماً) بأمر واحد:

```text
https://graph.facebook.com/v23.0/oauth/access_token?grant_type=fb_exchange_token&client_id=<APP_ID>&client_secret=<APP_SECRET>&fb_exchange_token=<SHORT_TOKEN>
```

3. احصل على معرّف الصفحة:
   `https://graph.facebook.com/v23.0/me/accounts?access_token=<LONG_LIVED_USER_TOKEN>`
4. أدخل:
   - `FB_PAGE_ID` ← `id`
   - `FB_PAGE_ACCESS_TOKEN` ← `access_token` **الخاص بالصفحة** (وليس بالحساب الشخصي).

> النظام يستبدل توكن الحساب تلقائياً بتوكن الصفحة وقت التشغيل عبر `/me/accounts` ما دام التوكن سارياً، لكن إبقاء توكن الصفحة الصحيح هنا هو الأصل (وهو ما تفحصه فحوصات `facebook_token_exchange`).

**الصلاحية تنتهي بعد 60 يوماً** — جدّدها كل شهر، وإلا تفشل النشرة بصيغة `Error 190`.

## 4. ربط إنستغرام (Professional)

1. إنستغرام ← Settings ← **Account type → Professional** (مجاني).
2. اربط حسابك بصفحة فيسبوك من **الإعدادات ← حسابات ومواقع** (Facebook ← Instagram).
3. من Graph API Explorer اختر **Instagram账号** ← وصّل الحساب ← أنشئ توكن.
4. احصل على المعرّف:
   `https://graph.facebook.com/v23.0/me/accounts?access_token=<IG_TOKEN>` أو من إعدادات التطبيقات.
5. أدخل: `IG_USER_ID` و `IG_ACCESS_TOKEN`.

> إنستغرام ينشر **صوراً/فيديو فقط** — لا منشور نصي خالص. لذلك نحتاج `MEDIA_BASE_URL` (رابط عام للصورة المُولَّدة).

## 5. رفع الرسومات (لإنستغرام)

النظام يولّد PNG محلياً. إنستغرام يحتاج رابطاً **عاماً**. الخيارات بلا بطاقة ائتمان:

| الخيار | التفاصيل |
|---|---|
| **مستودع عام للصور (موصى به)** | مستودع `saqr-assets` عام على GitHub ← رابط `raw.githubusercontent.com` يصبح `MEDIA_BASE_URL` |
| Cloudflare R2 | 10 غيغا مجاناً — قد يتطلب وسيلة دفع |

مثال: `MEDIA_BASE_URL=https://raw.githubusercontent.com/SAQR607/saqr-assets/main`

## 6. الاختبار قبل التشغيل

```text
# 1) تأكد أن DRY_RUN=1 (الافتراضي) — لن يُنشر شيء
python -m saqr_team.cli task-add publish --payload '{"content_id":"CNT-..."}'
python -m saqr_team.cli task-run

# 2) راجع publish_log: الحالة يجب أن تكون dry_run
python -m saqr_team.cli status

# 3) للتشغيل الحقيقي: غيّر DRY_RUN=0 في GitHub Secrets ثم أعد الاختبار
```

أعطال شائعة:

| الخطأ | السبب والحل |
|---|---|
| `Meta 190` | توكن منتهٍ أو توكن حساب وليس توكن الصفحة → جدّد/أعد إدخاله (§3). النظام يستبدل توكن الحساب تلقائياً بتوكن الصفحة عبر `/me/accounts`، وفحص `facebook_token_exchange` يوضّح الحالة |
| `Meta 10` | صلاحية ناقصة → أضف `pages_manage_posts` |
| `Instagram needs a public media URL` | لم يُضبط `MEDIA_BASE_URL` أو لم تُرسم الصورة |
| `(#200) ... requires page engagement` | التوكن حساب شخصي وليس توكن الصفحة |
| النشر يتكرر بعد فشل | مستحيل: `publish_log.dedupe_key` فريد لكل (محتوى + منصة) |
