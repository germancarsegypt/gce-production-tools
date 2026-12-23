# orchestrator — بايب لاين واحد، وكل خطوة لها بديل

الملف ده هو الخريطة والكود اللي بيخلّي الموارد تشتغل مع بعض. مش أداة واحدة: راوتر واحد
(`quota-router` على Cloudflare) بيندّي كل خطوة على أول مزوّد شغّال، ولو وقع أو حظر الخطوة
بتمشي على البديل **لوحدها** — واللي بيحصل كله بيتسجّل في D1.

- **الـworker:** `<router-url>` — اللينك مش مكتوب في الكود؛ متظبّط في repo variable اسمه `GCE_ROUTER_URL`
- **الكود:** `src/index.mjs` (الراوتر + الأوركسترا) و`src/map.mjs` (الخريطة)
- **قاعدة البيانات:** D1 `quota_ledger` — جداول `providers` و`calls` (الراوتر النصي)،
  و`step_runs` و`provider_health` (الأوركسترا).

## الخريطة

| # | الخطوة | الأساسي | البديل | الحالة |
|---|--------|---------|--------|--------|
| ١ | سكربت | Gemini | Groq → Cloudflare Workers AI → OpenRouter → Cohere → GitHub Models | الأساسي والبديل الأول متجرّبين |
| ٢ | مصادر | سحب الصفحة مباشرة (بلا مفتاح) + حكم Gemini | الحكم على Groq → Cloudflare | متجرّب |
| ٣ | صوت (إنتاج) | Edge TTS · `ar-EG-ShakirNeural` | الـworker: Gemini TTS → gtts | متجرّب حي (الصوتين في التقرير) |
| ٣-ب | صوت (API) | Gemini TTS | gtts | متجرّب حي |
| ٤ | تفريغ | Whisper على Cloudflare | Whisper على Groq → Gemini | متجرّب حي |
| ٥ | صورة | flux-1-schnell على Cloudflare | SDXL على Cloudflare | متجرّب |
| ٦ | رندر | GitHub Actions (٤ معالج/١٦ جيجا) | n8n على Railway | Actions شغّال؛ التشغيل من الـAPI محتاج توكن ريبو |
| ٧ | فحص | `gates/` + `tools/video_qc.py` جوه وظيفة الرندر | نفس الكود على الجهاز | كود ثابت — مفيش مزوّد يقع |
| ٨ | جدولة | كرون GitHub Actions | كرون الـworker → n8n | Actions شغّال |
| ٩ | رفع | YouTube API من جوه Actions | n8n | محتاج توكن ريبو |
| ١٠ | تخزين | آرتيفاكتس Actions | Hugging Face dataset `germancarsegypt/gce-archive` | HF متجرّب حي |

### اللي اتشال من الخريطة (وإحنا مش بنرجّعه بالغلط)

| المورد | السبب |
|---|---|
| Oracle Cloud | الكارت اترفض في آخر خطوة |
| Lightning AI | بيرفض أرقام مصر |
| Kaggle | طلب صورة بطاقة/جواز على خدمة تحقق تالتة |
| Paperspace · Koyeb · Fly.io | بيطلبوا كارت |
| Mistral | المفتاح واقف: محتاج اشتراك |
| SambaNova | المفتاح واقف: محتاج كريدت |
| Cerebras | بيطلب كارت |
| Vercel | بيشغّل مواقع ووظايف صغيرة — مش بايثون ولا ffmpeg |
| Fish Audio | محمد قرر يرجع لصوت Edge المصري المجاني |
| Hugging Face Inference | `api-inference.huggingface.co` مش بيتحل من الشبكة أصلًا — الحساب للتخزين بس |

## الإثبات (٢٣ ديسمبر ٢٠٢٦، على الهوا)

**١) الصوت — الأساسي:**

```
{"provider": "edge", "voice": "ar-EG-ShakirNeural", "bytes": 34272, "duration_s": 5.712}
```

**٢) نفس السطر والأساسي بيفشل قصدًا (`--force-fail-edge`):**

```
{"provider": "gemini_tts", "bytes": 219450, "duration_s": 4.571, "content_type": "audio/wav"}
```

**٣) الـworker لوحده، لما Gemini يفشل قصدًا:** `gtts` — ٥٣١٨٤ بايت، ٦٫٦ ثانية.

**٤) الصوت اللي طلع فعلًا كلام:** الملف رجع على خطوة التفريغ (`cf_whisper`) وطلع
«الطلبة بتخرر زيت لما الكوعة تبوز وده بيخلي الموتور يسخن» — يعني الجملة الصح، مش صوت فاضي.

**٥) التخزين:** `orchestrator/proof-2026-12-23.json` اترفع على `germancarsegypt/gce-archive`.

### حقيقة اتأكدت منها بالطريق

Cloudflare Workers **بترفض** تفتح WebSocket لسيرفر مايكروسوفت (`TypeError: Fetch API cannot
load: wss://speech.platform.bing.com...`). فمكان Edge هو وظيفة الرندر (الـrunner أو الجهاز)،
والـworker بيمسك البديل. عشان كده الخطوة اسمها `voice` (إنتاج) و`tts` (API).

## التشغيل

```sh
# سطر واحد، الإنتاج العادي (Edge)
GCE_ROUTER_TOKEN=... python3 voice/tts.py --text "الطلمبة بتخر زيت" --out vo/line_001.mp3

# إثبات الـfallback
GCE_ROUTER_TOKEN=... python3 voice/tts.py --text "..." --out x.mp3 --force-fail-edge

# أي خطوة من الـAPI
curl -X POST "$GCE_ROUTER_URL/step" \
  -H "Authorization: Bearer $GCE_ROUTER_TOKEN" -H 'content-type: application/json' \
  -d '{"step":"stt","input":{"audio_url":"https://..."}}'
```

الـendpoints: `GET /health` · `GET /ledger` · `GET /map` · `GET /runs` ·
`POST /route` (الراوتر النصي القديم، زي ما هو) · `POST /step` · `POST /selftest`.

## النشر

```sh
cd orchestrator
CLOUDFLARE_API_TOKEN=... npx wrangler deploy
```

الأسرار في الـworker (مش في الكود ولا في الريبو): `ROUTER_TOKEN` · `ORCH_TOKEN` ·
`GEMINI_KEY` · `GROQ_KEY` · `CF_AI_KEY` · `OPENROUTER_KEY` · `COHERE_KEY` · `GITHUB_KEY` ·
`HF_KEY`. اختياري: `N8N_WEBHOOK` · `N8N_TOKEN`.

## الفجوات اللي لسه

1. **تشغيل الرندر من الـAPI:** التوكن الموجود (`GITHUB_KEY`) بيرفض بـ٤٠٣
   (`Resource not accessible by personal access token`). محتاج fine-grained PAT بصلاحية
   `Actions: write` على الريبو. لحد ما يتضبط، الرندر بيمشي بالكرون أو بإيد.
2. **gtts فصحى مش مصرية:** بيتقفل كآخر حل في خطوة الصوت النهائية، وبيتفتح بس لو Edge وGemini وقعوا.
3. **n8n:** الـwebhook مش متسجّل، فمساره في الخريطة `needs_token` زي الرندر.
