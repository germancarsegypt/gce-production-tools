/**
 * map.mjs — خريطة الإنتاج: كل خطوة، مزوّدها الأساسي، وبدايلها بالترتيب.
 *
 * القاعدة: الترتيب هو اللي بيتنفّذ. أول مزوّد يردّ صح هو اللي بيخدم الطلب،
 * واللي قبله لو وقع أو حظر بيتخطّى لوحده وبيتسجل في D1.
 *
 * كل مزوّد هنا لازم يكون **متحقق منه على شغل حقيقي** — مش نظري.
 * المزوّد اللي مش مفعّل بيتشال من السلسلة، مش بيتساب أمل.
 */

export const STEPS = {
  // ١. كتابة السكربت — نص عربي مصري
  script: {
    label: "سكربت",
    kind: "text",
    chain: ["gemini", "groq", "cloudflare", "openrouter", "cohere", "github"],
    note: "نفس سلاسل الراوتر النصي القديم، بنفس الجدول في D1 (providers).",
  },

  // ٢. المصادر — سحب الصفحة ثم حكم على الادعاء
  sources: {
    label: "مصادر",
    kind: "text",
    chain: ["webfetch", "jina", "gemini", "groq", "cloudflare"],
    note: "webfetch مش محتاج مفتاح: السحب مباشر. لو الموقع حظر السحب المباشر، jina (r.jina.ai) بيسحب نفس الصفحة ماركداون بلا مفتاح. الحكم على الادعاء بيمشي على سلسلة LLM.",
  },

  // ٣. الصوت في الإنتاج — اللهجة المصرية خط أحمر
  //    بيتنفّذ في وظيفة الرندر (orchestrator/voice/tts.py): Edge على الـrunner،
  //    ولو فشل بينادي الـworker على /step tts (Gemini) — بديل تلقائي.
  voice: {
    label: "صوت (إنتاج)",
    kind: "job",
    chain: ["gha_vo_shard", "edge", "gemini_tts", "gtts"],
    note: "الأساسي بقى Edge **موزّع**: .github/workflows/vo-shard.yml بيقسّم الأسطر على ٤–٨ jobs متوازية، كل واحد من IP مختلف، فالـthrottle بتاع مايكروسوفت بيتفك. المقاس الحقيقي: ٤٠ ملف من ٤١ في ٢١٫٣ دقيقة، مقابل ساعة+ من IP واحد. لو Actions وقع أو حظر: tts.py بينادي الـworker (Gemini TTS) فورًا، وبعده gtts.",
  },

  // ٣-ج. بوابة جودة الصوت — بعد التوليد وقبل الرندر
  voice_qc: {
    label: "فحص صوت",
    kind: "local",
    chain: ["gha_audio_qc", "local_audio_qc"],
    note: "tools/audio_qc.py جوه episode.yml: بيقيس LUFS والذروة والتقطيع ونغمة الشبكة والطور. اللي بيوقف النشر: clipped · hum50 · hum60 · out_of_phase. quiet/loud بيعدّوا لأن سطر TTS خام طبيعي تحت -14.",
  },

  // ٣-ب. صوت سريع من الـworker نفسه (من غير رندر)
  tts: {
    label: "صوت (API)",
    kind: "audio",
    chain: ["gemini_tts", "gtts"],
    note: "Gemini TTS أساسي هنا (اتجرّب حي وطلع صوت عربي، والتفريغ رجّع نفس الجملة). gtts بلا مفتاح كآخر حل — فصحى مش مصرية، فبيتقفل على خطوة الصوت النهائية لو الاتنين وقعوا.",
  },

  // ٤. تفريغ صوت لكابشن كلمة بكلمة
  stt: {
    label: "تفريغ",
    kind: "text",
    chain: ["cf_whisper", "groq_whisper", "gemini_audio"],
    note: "التلاتة بيفهموا عربي. Whisper على Cloudflare مجاني بالوحدات اليومية.",
  },

  // ٥. صورة كارت / خلفية
  image: {
    label: "صورة",
    kind: "image",
    chain: ["cf_flux", "cf_sdxl"],
    note: "flux-1-schnell أسرع وأرخص وحدة على Cloudflare. SDXL بديل على نفس الحساب (نفس المزوّد). مفيش مزوّد صور مستقل شغّال: pollinations بيرد 402 من IP الـworker، وHF Inference مش موجود. البديل الحقيقي لو Cloudflare وقع = صور من أرشيف القناة.",
  },

  // ٦. رندر الحلقة — ffmpeg محتاج معالج ورام
  render: {
    label: "رندر",
    kind: "dispatch",
    chain: ["gha_render", "n8n_render"],
    note: "GitHub Actions: ٤ معالج/١٦ جيجا، مقاس ١٫٠٣ ثانية للفريم. n8n على Railway بديل للوظايف الصغيرة.",
  },

  // ٧. الفحص — بوابة الإملاء + video_qc
  qc: {
    label: "فحص",
    kind: "local",
    chain: ["gha_qc", "local_qc"],
    note: "الفحص كود ثابت (gates + video_qc + audio_qc) — مفيش مزوّد يقع. البديل هو نفس الكود على جهاز تاني.",
  },

  // ٨. الجدولة
  schedule: {
    label: "جدولة",
    kind: "local",
    chain: ["gha_cron", "cf_cron", "n8n_cron"],
    note: "كرون GitHub Actions أساسي، كرون الـworker بديل، n8n تالت.",
  },

  // ٩. الرفع
  upload: {
    label: "رفع",
    kind: "dispatch",
    chain: ["gha_upload", "n8n_upload"],
    note: "يوتيوب بالـAPI من داخل Actions. تيك توك ممنوع بالـAPI (شروطهم) — رفع من المتصفح.",
  },

  // ١٠. التخزين
  store: {
    label: "تخزين",
    kind: "dispatch",
    chain: ["gha_artifact", "hf_dataset"],
    note: "آرتيفاكتس Actions أساسي (مفيش مفتاح زيادة). Hugging Face dataset بديل دائم لو ضبط HF_KEY في الـworker.",
  },
};

/**
 * تفاصيل كل مزوّد: إيه اللي بيحتاجه، وإيه نوعه، وحالته الحقيقية.
 *   verified    = اتجرّب على شغل حقيقي وردّ صح
 *   needs_token = الكود جاهز بس المفتاح الحالي مش بيسمح (بيتسجل في التقرير، مش بيعدّي)
 *   local       = بيتنفّذ جوه وظيفة الرندر/الكرون مش من الـworker
 */
export const PROVIDERS = {
  // ===== نص =====
  gemini: { kind: "llm", needs: ["GEMINI_KEY"], status: "verified" },
  groq: { kind: "llm", needs: ["GROQ_KEY"], status: "verified" },
  cloudflare: { kind: "llm", needs: ["CF_AI_KEY"], status: "verified" },
  openrouter: { kind: "llm", needs: ["OPENROUTER_KEY"], status: "verified" },
  cohere: { kind: "llm", needs: ["COHERE_KEY"], status: "verified" },
  github: { kind: "llm", needs: ["GITHUB_KEY"], status: "needs_token" },
  webfetch: { kind: "fetch", needs: [], status: "verified" },
  jina: { kind: "fetch", needs: [], status: "verified" },

  // ===== صوت =====
  edge: { kind: "tts", needs: [], status: "verified" },
  gemini_tts: { kind: "tts", needs: ["GEMINI_KEY"], status: "verified" },
  gtts: { kind: "tts", needs: [], status: "verified" },

  // ===== تفريغ =====
  cf_whisper: { kind: "stt", needs: ["CF_AI_KEY", "CF_ACCOUNT"], status: "verified" },
  groq_whisper: { kind: "stt", needs: ["GROQ_KEY"], status: "verified" },
  gemini_audio: { kind: "stt", needs: ["GEMINI_KEY"], status: "verified" },

  // ===== صور =====
  cf_flux: { kind: "image", needs: ["CF_AI_KEY", "CF_ACCOUNT"], status: "verified" },
  cf_sdxl: { kind: "image", needs: ["CF_AI_KEY", "CF_ACCOUNT"], status: "verified" },

  // ===== تشغيل =====
  gha_render: { kind: "dispatch", needs: ["GITHUB_KEY", "GH_REPO"], status: "needs_token" },
  gha_vo_shard: { kind: "dispatch", needs: ["GITHUB_KEY", "GH_REPO"], status: "needs_token" },
  gha_audio_qc: { kind: "local", needs: [], status: "verified" },
  local_audio_qc: { kind: "local", needs: [], status: "verified" },
  gha_upload: { kind: "dispatch", needs: ["GITHUB_KEY", "GH_REPO"], status: "needs_token" },
  gha_artifact: { kind: "local", needs: [] },
  gha_qc: { kind: "local", needs: [] },
  gha_cron: { kind: "local", needs: [] },
  cf_cron: { kind: "local", needs: [] },
  local_qc: { kind: "local", needs: [] },
  hf_dataset: { kind: "dispatch", needs: ["HF_KEY", "HF_REPO"], status: "verified" },
  n8n_render: { kind: "dispatch", needs: ["N8N_WEBHOOK"] },
  n8n_upload: { kind: "dispatch", needs: ["N8N_WEBHOOK"] },
  n8n_cron: { kind: "local", needs: [] },
};

/** إيه اللي اتشال من الخريطة وليه — عشان محدش يرجّعه بالغلط. */
export const EXCLUDED = [
  { name: "Oracle Cloud", why: "الكارت اترفض في آخر خطوة، الحساب مش مفعّل" },
  { name: "Lightning AI", why: "بيرفض أرقام مصر" },
  { name: "Kaggle", why: "طلب صورة بطاقة/جواز على خدمة تحقق تالتة — مرفوض" },
  { name: "Paperspace", why: "بيطلب كارت" },
  { name: "Koyeb / Fly.io", why: "بيطلبوا كارت" },
  { name: "Mistral", why: "المفتاح واقف: محتاج اشتراك" },
  { name: "SambaNova", why: "المفتاح واقف: محتاج كريدت" },
  { name: "Cerebras", why: "بيطلب كارت (card_required=1 في الجدول)" },
  { name: "Vercel", why: "بيشغّل مواقع ووظايف صغيرة — مش بايثون ولا ffmpeg" },
  { name: "Fish Audio", why: "محمد قرر يرجع لصوت Edge المصري المجاني — الاستنساخ اتقفل" },
  { name: "Hugging Face Inference", why: "api-inference.huggingface.co مش بيتحل من الشبكة أصلًا — الحساب شغّال للتخزين بس" },
  { name: "Pollinations (صور)", why: "شغّال من الشبكة العادية بس بيرد 402 من IP الـworker — مش بديل مضمون" },
];