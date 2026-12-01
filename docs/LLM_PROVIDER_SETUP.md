# إعداد مزوّدي الذكاء الاصطناعي — Groq (أساسي) + Cloudflare Workers AI (ثانوي)

نظام واحد، **مزوّدان بالضبط**: Groq للطابور الأساسي، وCloudflare Workers AI كخطة بديلة مجانية. لا Gemini ولا OpenRouter ولا غيرهما، ولا تدوير حسابات متعددة — نحترم حدود المنظمة ونلعب بالطابور والانتظار وترشيد التوكنز.

---

## 1. Groq (أساسي)

1. حساب مجاني: https://console.groq.com/keys ← `API Keys` ← Create API Key.
2. الطرفية متوافقة مع OpenAI:
   `LLM_GROQ_BASE_URL=https://api.groq.com/openai/v1`
3. المجاني له حدود طلبات/دقيقة وتوكنز (تُعلن في الـ headers، نحترمها ونتcool-down عند 429).
4. النموذج الافتراضي `openai/gpt-oss-120b` (نماذج Llama صارت حصرياً للشركات على Groq — 404 على الخطة المجانية)، ويُغيَّر بـ `LLM_GROQ_MODEL`.

## 2. Cloudflare Workers AI (ثانوي)

1. حساب مجاني على https://dash.cloudflare.com/workers-ai (لو التسجيل طلب بطاقة: **توقّف وأبلغ المالك**).
2. `ACCOUNT_ID` من عنوان لوحة الحساب، والتوكن من Workers AI ← API Tokens (صلاحية Workers AI فقط).
3. الطرفية مشتقة تلقائياً من المعرّف:
   `https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/v1`
4. **الخطة تبقى Free دائماً**: 10,000 Neurons/يوم تُصفَّر 00:00 UTC. لا خطة مدفوعة ولا رصيد مسبق ولا ترقية تلقائية — عند نفاد الحصة ينتقل الطلب لGroq أو ينتظر حتى إعادة التصفير.
5. النموذج الافتراضي `@cf/zai-org/glm-4.7-flash`، ونموذجه الأرخص للمهام البسيطة (نفس الحصة اليومية تماماً):
   `LLM_CLOUDFLARE_MODEL_CLASSIFY=@cf/ibm/granite-4.0-h-micro`
6. **ملاحظة صادقة**: استهلاك Neurons غير مُتاحة عبر API — نسجّل الطلبات والتوكنز ومرات الـ 429 فقط، ولا نخترع أرقاماً.

## 3. أسرار GitHub المطلوبة

| السر | القيمة |
|---|---|
| `LLM_PROVIDERS` | `groq,cloudflare` |
| `LLM_GROQ_API_KEY` | مفتاح Groq |
| `LLM_GROQ_MODEL` | `openai/gpt-oss-120b` |
| `LLM_CLOUDFLARE_ACCOUNT_ID` | معرّف الحساب |
| `LLM_CLOUDFLARE_API_TOKEN` | توكن Workers AI |

## 4. سلوك التوجيه (كيف نصمد داخل الحد المجاني)

- ترتيب ثابت: Groq أولاً، ثم Cloudflare. كل مفتاح/نموذج لكل مهمة عبر `LLM_<NAME>_MODEL_<TASK>`.
- **429 ≠ فشل**: يُبرَد المزوّد المعني (مع احترام `Retry-After`) والطلب يذهب للتالي فوراً.
- نفاد الحصة اليومية في Cloudflare ← تبريد حتى 00:00 UTC، ثم استئناف تلقائي.
- إن برَد المزوّدان معاً يبقى المهمة **في الطابور** (لا تُفقد، لا تُعيد محاولة بلا حدود).
- كل استدعاء يُسجَّل في `provider_usage` (طلبات/توكنز/مرات الـ 429) لتقرير صادق.
- مفاتيح الـ API لا تُخزَّن في الذاكرة الدائمة ولا تُرسل للنماذج أبداً، والـ logger يحجبها.

## 5. الاختبار بدون بيانات حقيقية

`pytest tests/test_router.py tests/test_memory.py` — كلها بمرحّلات وهمية (`httpx.MockTransport`) وقواعد بيانات ملفية معزولة. لا سر حقيقي في الحزمة.
