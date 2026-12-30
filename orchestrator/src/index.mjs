/**
 * quota-router + orchestrator — Cloudflare Worker + D1
 *
 * الجزء الأول: الراوتر النصي اللي كان شغّال (D1 جدول providers + cascade).
 * الجزء الثاني: الأوركسترا — كل خطوة إنتاج لها سلسلة مزوّدين، ولو الأساسي وقع
 *               أو حظر الخطوة تروح للبديل لوحدها، وكل محاولة بتتسجل في D1.
 *
 * مفيش أي مفتاح في الكود: مفاتيح المزوّدين أسرار Worker باسم <NAME>.
 */

import { STEPS, PROVIDERS, EXCLUDED } from "./map.mjs";
import { resetState, effectiveUsed, planBump, ledgerView } from "./reset.mjs";

const json = (o, s = 200) =>
  new Response(JSON.stringify(o, null, 2), {
    status: s,
    headers: { "content-type": "application/json; charset=utf-8" },
  });

const BUILD = "2026-12-30T01:20Z-orch2-workersai";
const nowIso = () => new Date().toISOString();
const nowMs = () => Date.now();

/* ==================================================================== */
/* ١) الراوتر النصي (زي ما كان بالحرف)                                   */
/* ==================================================================== */

async function ledger(env) {
  const { results } = await env.DB.prepare(
    "SELECT * FROM providers ORDER BY quality_rank DESC"
  ).all();
  return results || [];
}

function candidate(p, tier, nowMs) {
  if (Number(p.card_required) === 1) return null;
  if (String(p.status) === "skipped" || String(p.status) === "depleted") return null;
  const quota = Number(p.quota_tokens || 0);
  // reset_utc ممكن يكون تاريخ حقيقي، أو '00:00'، أو NULL — والثلاثة في الإنتاج.
  // القيمة الغلط (مش تاريخ ومش ساعة) معناها الصف مش شغال، مش «شغال بصمت».
  const used = effectiveUsed({ used: p.used_tokens, resetUtc: p.reset_utc, nowMs });
  if (used === null) return null;
  if (quota <= 0) return null; // كوتة غير متحققة = مقفول
  if (used >= quota) return null; // خلصت
  // provider.task_tier = أقل tier يخدمه (1 = الأغلى/الأقوى).
  if (Number(p.task_tier || 3) < tier) return null;
  return { ...p, used };
}

/**
 * الاستخدام اللي مش منسوب لمزوّد. `bump()` بتتنادى باسم التطبيق (groq_whisper ·
 * gemini_tts · edge …) والجدول فيه صفوف بأسماء المزوّدين — فالـUPDATE بيمسّ صفر
 * صفوف وبيرجع نجاح، والاستخدام يتوه في صمت.
 *
 * القرار: مانكسرش مسار الطلب (مفيش throw)، بنسجّل الاسم في جدول لوحده، وبنطبع
 * تحذير، و/health بيقول الأسماء دي. الاستخدام يفضل محسوب حتى لو مش منسوب.
 */
async function noteUnattributed(env, provider, tokens) {
  try {
    await env.DB.prepare(
      `CREATE TABLE IF NOT EXISTS unattributed (provider TEXT PRIMARY KEY, calls INTEGER NOT NULL DEFAULT 0, tokens INTEGER NOT NULL DEFAULT 0, updated_at TEXT)`
    ).run();
    await env.DB.prepare(
      `INSERT INTO unattributed (provider, calls, tokens, updated_at) VALUES (?, 1, ?, ?)
         ON CONFLICT(provider) DO UPDATE SET calls = calls + 1, tokens = tokens + excluded.tokens, updated_at = excluded.updated_at`
    ).bind(provider, Number(tokens || 0), nowIso()).run();
    console.warn(`[bump] مفيش صف للمزوّد "${provider}" — الاستخدام اتسجل في unattributed`);
  } catch (e) {
    console.error(`[bump] فشل تسجيل unattributed لـ"${provider}": ${e}`);
  }
}

async function bump(env, provider, tokens, status, resetUtc) {
  // تصفير الكوتة اليومية. قبل كده: used_tokens كان بيكبر للأبد وreset_utc
  // ما بيتقدّمش — والصفوف اللي reset_utc بتاعها '00:00' أو NULL كانت أسوأ:
  // Date.parse بترجع NaN فالشرط ما بيتنفذش أبدًا، والكوتة اليومية تبقى كوتة عمر.
  // القرار كله في reset.mjs عشان يتختبر بالكود الحقيقي (test/reset.test.mjs).
  const now = nowIso();
  let row = null;
  try {
    row = await env.DB.prepare("SELECT used_tokens, reset_utc FROM providers WHERE provider = ?")
      .bind(provider).first();
  } catch { row = null; }
  const plan = planBump({
    used: row ? row.used_tokens : 0,
    resetUtc: row ? row.reset_utc : null,
    tokens: tokens || 0,
    nowMs: Date.now(),
    explicitReset: resetUtc || null,
  });
  const res = await env.DB.prepare(
    `UPDATE providers SET used_tokens = ?, status = ?, reset_utc = COALESCE(?, reset_utc), updated_at = ? WHERE provider = ?`
  ).bind(plan.used, status, plan.reset, now, provider).run();
  // `changes = 0` معناه الـUPDATE مالمسش صف — يعني اسم المزوّد مش في الجدول.
  // ده مش نجاح: كان بيقري كأنه كتب، والعداد ما بيتحركش.
  const changed = res?.meta?.changes;
  if (changed === 0) await noteUnattributed(env, provider, tokens);
}

async function logCall(env, row) {
  await env.DB.prepare(
    `INSERT INTO calls (ts, provider, model, task_tier, status, http_code, tokens, ms, error) VALUES (?,?,?,?,?,?,?,?,?)`
  ).bind(nowIso(), row.provider || null, row.model || null, row.task_tier || null, row.status,
         row.http_code || null, row.tokens || 0, row.ms || 0, row.error || null).run();
}

async function route(env, inp) {
  const tier = Number(String(inp.task_tier || "T1").replace("T", "")) || 1;
  const maxTokens = Number(inp.max_tokens || 800);
  const temperature = Number(inp.temperature ?? 0.7);
  const system = inp.system || "You are a helpful assistant.";
  let attempts = Number(inp.attempts || 0);
  const tried = new Set();
  // force_fail: مزوّدين نتعامل معاهم كأنهم واقعين — لإثبات البديل بنداء حقيقي
  // على نفس الـendpoint، مش بإدخال في الكونفيج.
  const skip = new Set(Array.isArray(inp.force_fail) ? inp.force_fail.map(String) : []);

  while (attempts < 5) {
    const rows = await ledger(env);
    const t = Date.now();
    // الترتيب: سلسلة خطوة السكربت (Gemini → Groq → Workers AI → …) الأول،
    // وبعدين أي مزوّد تاني في الجدول بترتيب الجودة. قبل كده كان الترتيب
    // quality_rank بس — وGemini كان rank 6 (آخر واحد) فيبقى «الأساسي» اسم على
    // الورق. الـchain هي اللي البايبلاين بيمشي عليها فعلاً.
    const pref = STEPS.script.chain;
    const prefIdx = (name) => { const i = pref.indexOf(name); return i === -1 ? 999 : i; };
    const cands = rows.map(r => candidate(r, tier, t)).filter(Boolean)
      .filter(c => !tried.has(c.provider) && !skip.has(c.provider))
      .sort((a, b) => (prefIdx(a.provider) - prefIdx(b.provider)) ||
                      (Number(b.quality_rank) - Number(a.quality_rank)));
    if (!cands.length) {
      return { status: attempts ? "cascade_exhausted" : "no_provider", task_tier: tier,
               attempts, tried: [...tried], forced: [...skip] };
    }
    const p = cands[0];
    tried.add(p.provider);

    // Workers AI: تنفيذ مخصوص (بيجرّب صف D1، وبعده موديلات احتياطية على نفس الحساب).
    if (p.provider === "cloudflare") {
      const tcf = Date.now();
      try {
        const out = await cfAiText(env, { prompt: inp.prompt || "", system, max_tokens: maxTokens, temperature });
        const ms = Date.now() - tcf;
        const tokens = Number(out.tokens || 0);
        await logCall(env, { provider: "cloudflare", model: out.model, task_tier: tier, status: "success", http_code: 200, tokens, ms });
        const rem = Number(p.quota_tokens) > 0
          ? Math.round(100 * (1 - (p.used + tokens) / Number(p.quota_tokens))) : null;
        return { status: "ok", provider: "cloudflare", model: out.model, text: out.text,
                 tokens, remaining_pct: rem, attempts, tried: [...tried], forced: [...skip], via: out.via };
      } catch (e) {
        const ms = Date.now() - tcf;
        await logCall(env, { provider: "cloudflare", model: p.model, task_tier: tier,
                             status: e.kind === "auth" ? "no_key" : "error", http_code: e.code || 0, ms,
                             error: String(e.message || e).slice(0, 300) });
        attempts++;
        continue;
      }
    }

    const keyName = `${String(p.credential_name || p.provider).toUpperCase()}_KEY`;
    const key = env[keyName];
    if (!key) {
      await logCall(env, { provider: p.provider, model: p.model, task_tier: tier, status: "no_key" });
      attempts++;
      continue;
    }
    const t0 = Date.now();
    let code = 0, body = {}, text = "", tokens = 0, retryAfter = 0;
    try {
      const res = await fetch(`${p.base_url.replace(/\/$/, "")}/chat/completions`, {
        method: "POST",
        headers: { "content-type": "application/json", authorization: `Bearer ${key}` },
        body: JSON.stringify({
          model: p.model,
          messages: [{ role: "system", content: system }, { role: "user", content: inp.prompt || "" }],
          max_tokens: maxTokens, temperature
        })
      });
      code = res.status;
      retryAfter = Number(res.headers.get("retry-after") || 0);
      const raw = await res.text();
      try { body = JSON.parse(raw); } catch { body = { raw }; }
      if (code >= 200 && code < 300) {
        text = body?.choices?.[0]?.message?.content || "";
        tokens = Number(body?.usage?.total_tokens || 0);
      }
    } catch (e) {
      code = 0; body = { error: { message: String(e) } };
    }
    const ms = Date.now() - t0;
    const remaining = Math.round(100 * (1 - (p.used + tokens) / Number(p.quota_tokens)));

    // 2xx بنص فاضي = مش نجاح. الموديلات اللي بتصرف السقف على reasoning بترجّع
    // 200 وcontent فاضي (finish_reason=length) — وكان الراوتر بيسلّم "" كأنه رد.
    // الطلب اللي بياخد رد فاضي لازم يكمّل على اللي بعده.
    if (code >= 200 && code < 300 && !String(text || "").trim()) {
      await logCall(env, { provider: p.provider, model: p.model, task_tier: tier, status: "empty", http_code: code, ms, error: "رد فاضي" });
      attempts++;
      continue;
    }

    if (code >= 200 && code < 300) {
      await bump(env, p.provider, tokens, "active", null);
      await logCall(env, { provider: p.provider, model: p.model, task_tier: tier, status: "success", http_code: code, tokens, ms });
      return { status: "ok", provider: p.provider, model: p.model, text, tokens, remaining_pct: remaining,
               attempts, tried: [...tried], forced: [...skip] };
    }
    if (code === 429) {
      await logCall(env, { provider: p.provider, model: p.model, task_tier: tier, status: "rate_limit", http_code: code, ms, error: "429" });
      if (retryAfter > 0 && retryAfter <= 5) await new Promise(r => setTimeout(r, retryAfter * 1000));
      attempts++;
      continue; // جرّب مزود تاني بدل ما نعلّق الطلب
    }
    const msg = (body?.error?.message || "").slice(0, 300);
    // 5xx أو فشل شبكة = عطل مؤقت: نجرّب اللي بعده من غير ما نحرق المزوّد ٢٤ ساعة.
    if (code === 0 || code >= 500) {
      await logCall(env, { provider: p.provider, model: p.model, task_tier: tier, status: "transient", http_code: code, ms, error: msg });
      attempts++;
      continue;
    }
    // 4xx (مفتاح غلط، صلاحية، موديل مش موجود، فلوس) = المزوّد مش صالح دلوقتي.
    const resetUtc = new Date(Date.now() + 86400000).toISOString();
    await bump(env, p.provider, 0, "depleted", resetUtc);
    await logCall(env, { provider: p.provider, model: p.model, task_tier: tier, status: "depleted", http_code: code, ms, error: msg });
    attempts++;
  }
  return { status: "waiting_human", reason: "cascade exhausted after 5 attempts", task_tier: tier,
           tried: [...tried], forced: [...skip] };
}

/* ==================================================================== */
/* ٢) أدوات                                                             */
/* ==================================================================== */

class PErr extends Error {
  constructor(message, { code = 0, kind = "error" } = {}) {
    super(message);
    this.code = code;
    this.kind = kind; // error | auth | rate | no_key | bad_input
  }
}

const b64ToBytes = (b64) => {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
};

const bytesToB64 = (u8) => {
  let s = "";
  const chunk = 0x8000;
  for (let i = 0; i < u8.length; i += chunk) {
    s += String.fromCharCode.apply(null, u8.subarray(i, i + chunk));
  }
  return btoa(s);
};

/** PCM خام (من Gemini) → WAV صالح للمونتاج */
function wavFromPcm(pcm, sampleRate = 24000, channels = 1, bits = 16) {
  const dataLen = pcm.length;
  const blockAlign = channels * (bits / 8);
  const buf = new ArrayBuffer(44 + dataLen);
  const dv = new DataView(buf);
  const w = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
  w(0, "RIFF"); dv.setUint32(4, 36 + dataLen, true); w(8, "WAVE");
  w(12, "fmt "); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true);
  dv.setUint16(22, channels, true); dv.setUint32(24, sampleRate, true);
  dv.setUint32(28, sampleRate * blockAlign, true); dv.setUint16(32, blockAlign, true);
  dv.setUint16(34, bits, true); w(36, "data"); dv.setUint32(40, dataLen, true);
  new Uint8Array(buf, 44).set(pcm);
  return new Uint8Array(buf);
}

const sha256HexUpper = async (str) => {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(str));
  return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, "0")).join("").toUpperCase();
};

const htmlToText = (html) =>
  html
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/\s+/g, " ")
    .trim();

/* ==================================================================== */
/* ٣) مزوّدون                                                            */
/* ==================================================================== */

const IMPL = {};

/* ---------- نص: أي مزوّد من جدول D1 ---------- */
async function llmCall(env, providerName, inp) {
  const row = (await ledger(env)).find(r => r.provider === providerName);
  if (!row) throw new PErr(`${providerName} مش موجود في جدول المزوّدين`, { kind: "no_key" });
  if (Number(row.card_required) === 1) throw new PErr(`${providerName} بيطلب كارت`, { kind: "no_key" });
  if (String(row.status) === "skipped") throw new PErr(`${providerName} متوقف في الجدول`, { kind: "no_key" });
  const keyName = `${String(row.credential_name || row.provider).toUpperCase()}_KEY`;
  const key = env[keyName];
  if (!key) throw new PErr(`مفتاح ${keyName} مش مضبوط`, { kind: "no_key" });

  const t0 = nowMs();
  let res, raw, body = {};
  try {
    res = await fetch(`${row.base_url.replace(/\/$/, "")}/chat/completions`, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${key}` },
      body: JSON.stringify({
        model: row.model,
        messages: [
          { role: "system", content: inp.system || "You are a helpful assistant." },
          { role: "user", content: inp.prompt || "" },
        ],
        max_tokens: Number(inp.max_tokens || 900),
        temperature: Number(inp.temperature ?? 0.6),
      }),
    });
    raw = await res.text();
  } catch (e) {
    throw new PErr(`${providerName}: ${String(e)}`, { kind: "error" });
  }
  try { body = JSON.parse(raw); } catch { body = { raw }; }
  if (!res.ok) {
    const kind = res.status === 401 || res.status === 403 || res.status === 402 ? "auth"
      : res.status === 429 ? "rate" : "error";
    throw new PErr(`${providerName} ${res.status}: ${(body?.error?.message || raw || "").slice(0, 200)}`,
      { code: res.status, kind });
  }
  const text = body?.choices?.[0]?.message?.content || "";
  if (!text) throw new PErr(`${providerName} رجّع نص فاضي`, { kind: "error" });
  await bump(env, row.provider, Number(body?.usage?.total_tokens || 0), "active", null);
  return { text, model: row.model, tokens: Number(body?.usage?.total_tokens || 0), ms: nowMs() - t0 };
}

for (const name of ["gemini", "groq", "openrouter", "cohere", "github"]) {
  IMPL[name] = { kind: "llm", run: (env, inp) => llmCall(env, name, inp) };
}

/* ---------- نص: Cloudflare Workers AI — البديل التالت ----------
 * ليه تنفيذ مخصوص ومش سطر واحد في الجدول: Workers AI ليه مسارين
 * (OpenAI-compatible و native ai/run)، والموديل في D1 ممكن يتشال من الحساب
 * في أي وقت. الصف الواحد في الجدول بيقف لوحده لو الموديل مات — وده بالظبط
 * اللي بيخلّي «بديل» يبقى موجود على الورق ومش بيرد.
 *
 * الترتيب: نفس اللي كان شغّال (صف D1 على llmCall) → نفس الموديل على
 * الـOpenAI-compatible → موديلات احتياطية على نفس الحساب → الـnative endpoint.
 * كل مسار بيتسجل، ولو كله وقع الخطأ بيقول المسارات اللي اتجربت.
 */
/* سقف النيورونات اليومي لمسار النص على Workers AI.
 * السبب: حساب Cloudflare بيقول default_usage_model = standard، يعني ممكن يكون
 * على خطة Workers المدفوعة — والنيورون فوق الـ١٠٬٠٠٠ المجانية بيتحاسب عليه.
 * قاعدة محمد: صفر مصروف. فالمسار ده بيتوقف لوحده عند السقف وبيسيب السلسلة تكمل
 * على OpenRouter/Cohere، بدل ما يكمّل بصمت على فلوس.
 * الرقم محسوب على القياس الحقيقي: ١٠٧ توكن = ١١٫٨٦ نيورون (~٠٫١١ لكل توكن).
 */
const AI_TEXT_CAP = (env) => Number(env.AI_TEXT_CAP || 3000);
const estNeurons = (tokens, text, prompt) => {
  const t = Number(tokens || 0) || Math.round(((text || "").length + (prompt || "").length) / 4);
  return Math.ceil(t * 0.12) + 2;
};

async function aiTextSpent(env) {
  const day = new Date().toISOString().slice(0, 10);
  try {
    await env.DB.prepare(
      `CREATE TABLE IF NOT EXISTS ai_budget (day TEXT, provider TEXT, neurons REAL NOT NULL DEFAULT 0, calls INTEGER NOT NULL DEFAULT 0, updated_at TEXT, PRIMARY KEY (day, provider))`
    ).run();
    const row = await env.DB.prepare(
      "SELECT neurons, calls FROM ai_budget WHERE day = ? AND provider = ?"
    ).bind(day, "cloudflare_text").first();
    return { day, neurons: Number(row?.neurons || 0), calls: Number(row?.calls || 0) };
  } catch {
    return { day, neurons: 0, calls: 0, error: true };
  }
}

async function aiTextSpend(env, neurons) {
  const day = new Date().toISOString().slice(0, 10);
  try {
    await env.DB.prepare(
      `INSERT INTO ai_budget (day, provider, neurons, calls, updated_at) VALUES (?,?,?,?,?)
         ON CONFLICT(day, provider) DO UPDATE SET neurons = neurons + excluded.neurons, calls = calls + excluded.calls, updated_at = excluded.updated_at`
    ).bind(day, "cloudflare_text", Number(neurons || 0), 1, nowIso()).run();
  } catch { /* السقف مش بيرمي الطلب */ }
}

const CF_AI_MODELS = [
  "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
  "@cf/meta/llama-3.1-8b-instruct",
];

function cfAiTextOut(model, body, via) {
  const text = (body?.choices?.[0]?.message?.content || body?.result?.response || "").trim();
  const tokens = Number(body?.usage?.total_tokens || body?.result?.usage?.total_tokens || 0);
  if (!text) throw new PErr(`cloudflare ${model} رجّع نص فاضي (${via})`, { kind: "error" });
  return { text, model, tokens, via };
}

async function cfAiText(env, inp) {
  const key = env.CF_AI_KEY;
  const acct = env.CF_ACCOUNT;
  const tried = [];

  const cap = AI_TEXT_CAP(env);
  const spent = await aiTextSpent(env);
  if (spent.neurons >= cap) {
    throw new PErr(`Workers AI: سقف النيورونات اليومي للنص خلص (${Math.round(spent.neurons)}/${cap})`, { kind: "no_key" });
  }

  // ١) الصف اللي في D1 زي ما هو — ده اللي كان شغّال، مش بنلمسه.
  try {
    const out = await llmCall(env, "cloudflare", inp);
    await aiTextSpend(env, estNeurons(out.tokens, out.text, inp.prompt));
    return { ...out, via: "d1" };
  } catch (e) {
    tried.push(`d1: ${String(e.message || e).slice(0, 120)}`);
    if (e.kind === "no_key") throw e;
  }

  if (!key || !acct) throw new PErr("CF_AI_KEY/CF_ACCOUNT مش مضبوطين", { kind: "no_key" });
  const row = (await ledger(env).catch(() => [])).find(r => r.provider === "cloudflare");
  const models = [...new Set([row?.model, ...CF_AI_MODELS].filter(Boolean))];
  const messages = [
    { role: "system", content: inp.system || "You are a helpful assistant." },
    { role: "user", content: inp.prompt || "" },
  ];
  const maxTokens = Number(inp.max_tokens || 900);
  const temperature = Number(inp.temperature ?? 0.6);

  for (const model of models) {
    // ٢) OpenAI-compatible — نفس شكل رد OpenAI.
    try {
      const res = await fetch(
        `https://api.cloudflare.com/client/v4/accounts/${acct}/ai/v1/chat/completions`,
        {
          method: "POST",
          headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
          body: JSON.stringify({ model, messages, max_tokens: maxTokens, temperature }),
        }
      );
      const raw = await res.text();
      let body = {};
      try { body = JSON.parse(raw); } catch { body = { raw }; }
      if (res.ok) {
        const out = cfAiTextOut(model, body, "openai-compat");
        await bump(env, "cloudflare", out.tokens, "active", null);
        await aiTextSpend(env, estNeurons(out.tokens, out.text, inp.prompt));
        return out;
      }
      tried.push(`compat ${model}: ${res.status} ${(body?.errors?.[0]?.message || body?.error?.message || raw || "").slice(0, 100)}`);
      if (res.status === 401 || res.status === 403) {
        throw new PErr(`cloudflare ${res.status}: المفتاح مش مسموح له Workers AI`, { code: res.status, kind: "auth" });
      }
    } catch (e) {
      if (e instanceof PErr) throw e;
      tried.push(`compat ${model}: ${String(e).slice(0, 100)}`);
    }

    // ٣) الـnative endpoint — بيرجّع {result:{response}} ومش دايماً OpenAI-compatible.
    try {
      const res = await fetch(
        `https://api.cloudflare.com/client/v4/accounts/${acct}/ai/run/${model}`,
        {
          method: "POST",
          headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
          body: JSON.stringify({ messages, max_tokens: maxTokens, temperature }),
        }
      );
      const raw = await res.text();
      let body = {};
      try { body = JSON.parse(raw); } catch { body = { raw }; }
      if (res.ok) {
        const out = cfAiTextOut(model, body, "native");
        await bump(env, "cloudflare", out.tokens, "active", null);
        await aiTextSpend(env, estNeurons(out.tokens, out.text, inp.prompt));
        return out;
      }
      tried.push(`native ${model}: ${res.status} ${(body?.errors?.[0]?.message || raw || "").slice(0, 100)}`);
      if (res.status === 401 || res.status === 403) {
        throw new PErr(`cloudflare ${res.status}: المفتاح مش مسموح له Workers AI`, { code: res.status, kind: "auth" });
      }
    } catch (e) {
      if (e instanceof PErr) throw e;
      tried.push(`native ${model}: ${String(e).slice(0, 100)}`);
    }
  }

  throw new PErr(`cloudflare: كل المسارات فشلت — ${tried.join(" | ").slice(0, 400)}`, { kind: "error" });
}

IMPL.cloudflare = { kind: "llm", run: (env, inp) => cfAiText(env, inp) };

/* ---------- مصادر: سحب الصفحة + حكم ---------- */
async function collectPages(urls, cache, viaJina = false) {
  const out = [];
  for (const u of urls) {
    const key = (viaJina ? "jina:" : "") + u;
    if (cache && cache[key]) { out.push(cache[key]); continue; }
    const target = viaJina ? `https://r.jina.ai/${u}` : u;
    const r = await fetch(target, { headers: { "user-agent": "Mozilla/5.0 (compatible; gce-orchestrator/1.0)" } });
    if (!r.ok) throw new PErr(`سحب ${u} رجّع ${r.status}`, { code: r.status, kind: r.status >= 500 ? "error" : "bad_input" });
    const raw = await r.text();
    // jina بيرجّع ماركداون نضيف، والسحب المباشر بيرجّع HTML
    const page = { url: u, text: (viaJina ? raw : htmlToText(raw)).slice(0, 12000) };
    if (cache) cache[key] = page;
    out.push(page);
  }
  if (!out.length) throw new PErr("مفيش URLs", { kind: "bad_input" });
  return out;
}

async function judgeSources(env, pages, claim) {
  const body = pages.map(p => `### ${p.url}\n${p.text}`).join("\n\n");
  const ask = {
    system:
      "أنت مدقّق مصادر. من نص الصفحات اللي جاية، قول الادعاء مدعوم ولا لأ، واقتبس الجملة اللي بتدعمه بالحرف، " +
      "ولو مش مدعوم قول كده بصراحة. ما تخترعش اقتباس. ردك بالعربي المصري ومختصر.",
    prompt: `${claim ? `الادعاء: ${claim}\n\n` : ""}الصفحات:\n${body}`,
    max_tokens: 500,
    temperature: 0.2,
  };
  try {
    const g = await llmCall(env, "gemini", ask);
    return { text: g.text, judge: "gemini" };
  } catch (e) {
    const g = await llmCall(env, "groq", ask);
    return { text: g.text, judge: "groq" };
  }
}

IMPL.webfetch = {
  kind: "fetch",
  async run(env, inp, opts) {
    const pages = await collectPages(inp.urls || [inp.url].filter(Boolean), opts.cache, false);
    const j = await judgeSources(env, pages, inp.claim);
    return { text: j.text, judge: j.judge, pages: pages.length, via: "direct" };
  },
};

/* ---------- مصادر: قناة تانية للسحب لما الموقع يحظر السحب المباشر ---------- */
IMPL.jina = {
  kind: "fetch",
  async run(env, inp, opts) {
    const pages = await collectPages(inp.urls || [inp.url].filter(Boolean), opts.cache, true);
    const j = await judgeSources(env, pages, inp.claim);
    return { text: j.text, judge: j.judge, pages: pages.length, via: "jina" };
  },
};

/* ---------- صوت: Edge TTS (مصري، مجاني، بلا مفتاح) ---------- */
const EDGE_TRUSTED = "6A5AA1D4EAFF4E9FB37E23D68491D6F4";
const EDGE_GEC_VERSION = "2-143.0.3650.75";
const EDGE_UA =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) " +
  "Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0";

async function edgeSecMsGec() {
  let ticks = Math.floor(Date.now() / 1000) + 11644473600;
  ticks -= ticks % 300;
  return sha256HexUpper(`${ticks}${EDGE_TRUSTED}`);
}

const xmlEsc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

async function edgeTts(env, inp) {
  const text = String(inp.text || "").trim();
  if (!text) throw new PErr("text مطلوب", { kind: "bad_input" });
  const voice = inp.voice || env.EDGE_VOICE || "ar-EG-ShakirNeural";
  const rate = inp.rate || "+0%";
  const pitch = inp.pitch || "+0Hz";
  const gec = await edgeSecMsGec();
  const connId = crypto.randomUUID().replace(/-/g, "");
  const qs = new URLSearchParams({
    TrustedClientToken: EDGE_TRUSTED,
    "Sec-MS-GEC": gec,
    "Sec-MS-GEC-Version": EDGE_GEC_VERSION,
    ConnectionId: connId,
  });
  // في Cloudflare Workers لازم الاتصال يتبني بـhttps + Upgrade، مش wss://
  const url = `https://speech.platform.bing.com/consumer/speech/synthesize/readaloud/edge/v1?${qs}`;

  let ws;
  try {
    const res = await fetch(url, {
      headers: {
        Upgrade: "websocket",
        Connection: "Upgrade",
        "Sec-WebSocket-Version": "13",
        "User-Agent": EDGE_UA,
        Origin: "chrome-extension://jdiccldimpdaibmpdkjnbmckianbfold",
        Pragma: "no-cache",
        "Cache-Control": "no-cache",
        "Accept-Language": "en-US,en;q=0.9",
      },
    });
    ws = res.webSocket;
  } catch (e) {
    throw new PErr(`edge: فتح الاتصال فشل (${String(e)})`, { kind: "error" });
  }
  if (!ws) throw new PErr("edge: مفيش websocket في الرد", { kind: "error" });
  ws.accept();

  const chunks = [];
  let serviceError = "";
  const ts = new Date().toISOString();
  const done = new Promise((resolve, reject) => {
    const timer = setTimeout(() => resolve(), 30000);
    ws.addEventListener("message", (ev) => {
      const d = ev.data;
      if (typeof d === "string") {
        if (d.includes("Path:turn.end")) { clearTimeout(timer); resolve(); }
        else if (d.includes("Path:error") || d.includes("Path:turn.start") === false && d.includes("error")) {
          serviceError = d.slice(0, 300);
        }
      } else {
        const buf = new Uint8Array(d);
        if (buf.length < 2) return;
        const hlen = (buf[0] << 8) | buf[1];
        const header = new TextDecoder().decode(buf.subarray(2, 2 + hlen));
        if (header.includes("Path:audio")) chunks.push(buf.slice(2 + hlen));
      }
    });
    ws.addEventListener("close", () => { clearTimeout(timer); resolve(); });
    ws.addEventListener("error", () => { clearTimeout(timer); reject(new PErr("edge: websocket error", { kind: "error" })); });
  });

  ws.send(
    `X-Timestamp:${ts}\r\nContent-Type:application/json; charset=utf-8\r\nPath:speech.config\r\n\r\n` +
      JSON.stringify({
        context: {
          synthesis: {
            audio: {
              metadataoptions: { sentenceBoundaryEnabled: "false", wordBoundaryEnabled: "false" },
              outputFormat: "audio-24khz-48kbitrate-mono-mp3",
            },
          },
        },
      })
  );
  ws.send(
    `X-RequestId:${connId}\r\nContent-Type:application/ssml+xml\r\nX-Timestamp:${ts}Z\r\nPath:ssml\r\n\r\n` +
      `<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='ar-EG'>` +
      `<voice name='${voice}'><prosody pitch='${pitch}' rate='${rate}' volume='+0%'>${xmlEsc(text)}</prosody></voice></speak>`
  );

  await done;
  try { ws.close(); } catch { /* already closed */ }

  if (!chunks.length) throw new PErr(serviceError || "edge: مفيش صوت رجع", { kind: "error" });
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const out = new Uint8Array(total);
  let off = 0;
  for (const c of chunks) { out.set(c, off); off += c.length; }
  return { bytes: out, contentType: "audio/mpeg", voice, format: "mp3-24k" };
}

IMPL.edge = { kind: "tts", run: edgeTts };

/* ---------- صوت: Gemini TTS ---------- */
const GEMINI_TTS_MODELS = ["gemini-2.5-flash-preview-tts", "gemini-2.0-flash-preview-tts"];

IMPL.gemini_tts = {
  kind: "tts",
  async run(env, inp) {
    const key = env.GEMINI_KEY;
    if (!key) throw new PErr("GEMINI_KEY مش مضبوط", { kind: "no_key" });
    const text = String(inp.text || "").trim();
    if (!text) throw new PErr("text مطلوب", { kind: "bad_input" });
    let last = new PErr("gemini_tts: مفيش موديل رد");
    for (const model of GEMINI_TTS_MODELS) {
      let res, j = {};
      try {
        res = await fetch(
          `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
          {
            method: "POST",
            headers: { "content-type": "application/json", "x-goog-api-key": key },
            body: JSON.stringify({
              contents: [{ parts: [{ text }] }],
              generationConfig: {
                responseModalities: ["AUDIO"],
                speechConfig: { voiceConfig: { prebuiltVoiceConfig: { voiceName: inp.gemini_voice || "Kore" } } },
              },
            }),
          }
        );
        j = await res.json();
      } catch (e) {
        last = new PErr(`gemini_tts ${model}: ${String(e)}`, { kind: "error" });
        continue;
      }
      if (!res.ok) {
        const kind = res.status === 401 || res.status === 403 ? "auth" : res.status === 429 ? "rate" : "error";
        last = new PErr(`gemini_tts ${res.status}: ${JSON.stringify(j).slice(0, 200)}`, { code: res.status, kind });
        if (kind === "auth") throw last;
        continue;
      }
      const part = (j?.candidates?.[0]?.content?.parts || []).find(p => p.inlineData);
      if (!part) { last = new PErr("gemini_tts: الرد مفيهوش صوت"); continue; }
      const pcm = b64ToBytes(part.inlineData.data);
      const rate = Number((part.inlineData.mimeType || "").match(/rate=(\d+)/)?.[1] || 24000);
      return { bytes: wavFromPcm(pcm, rate), contentType: "audio/wav", voice: inp.gemini_voice || "Kore", format: "wav-pcm" };
    }
    throw last;
  },
};

/* ---------- صوت: Google Translate TTS (بلا مفتاح، آخر حل) ---------- */
IMPL.gtts = {
  kind: "tts",
  async run(env, inp) {
    const text = String(inp.text || "").trim();
    if (!text) throw new PErr("text مطلوب", { kind: "bad_input" });
    const lang = inp.lang || "ar";
    const parts = [];
    // الحد العملي للطلب الواحد ~١٨٠ حرف، فبنقسّم ونلزّق الـMP3 (فريمات متتالية).
    for (let i = 0; i < text.length; i += 180) {
      const piece = text.slice(i, i + 180);
      const u = `https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=${encodeURIComponent(lang)}&q=${encodeURIComponent(piece)}`;
      const r = await fetch(u, {
        headers: { "user-agent": "Mozilla/5.0", referer: "https://translate.google.com/" },
      });
      if (!r.ok) {
        throw new PErr(`gtts ${r.status}`, { code: r.status, kind: r.status === 429 ? "rate" : "error" });
      }
      const b = new Uint8Array(await r.arrayBuffer());
      if (b.length < 500) throw new PErr("gtts: رد صغير", { kind: "error" });
      parts.push(b);
    }
    const total = parts.reduce((n, c) => n + c.length, 0);
    const out = new Uint8Array(total);
    let off = 0;
    for (const c of parts) { out.set(c, off); off += c.length; }
    return { bytes: out, contentType: "audio/mpeg", voice: `gtts-${lang}`, format: "mp3" };
  },
};

/* ---------- تفريغ ---------- */
async function audioInput(inp) {
  if (inp.audio_b64) return { bytes: b64ToBytes(inp.audio_b64), mime: inp.mime || "audio/mpeg" };
  if (inp.audio_url) {
    const r = await fetch(inp.audio_url);
    if (!r.ok) throw new PErr(`تنزيل الصوت رجّع ${r.status}`, { code: r.status, kind: "bad_input" });
    return { bytes: new Uint8Array(await r.arrayBuffer()), mime: inp.mime || r.headers.get("content-type") || "audio/mpeg" };
  }
  throw new PErr("audio_b64 أو audio_url مطلوب", { kind: "bad_input" });
}

IMPL.cf_whisper = {
  kind: "stt",
  async run(env, inp) {
    const key = env.CF_AI_KEY, acct = env.CF_ACCOUNT;
    if (!key || !acct) throw new PErr("CF_AI_KEY/CF_ACCOUNT مش مضبوطين", { kind: "no_key" });
    const { bytes } = await audioInput(inp);
    let last = new PErr("cf_whisper: مفيش رد");
    for (const model of ["@cf/openai/whisper-large-v3-turbo", "@cf/openai/whisper"]) {
      const res = await fetch(`https://api.cloudflare.com/client/v4/accounts/${acct}/ai/run/${model}`, {
        method: "POST",
        headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
        body: JSON.stringify({ audio: bytesToB64(bytes), language: inp.language || "ar" }),
      });
      const j = await res.json().catch(() => ({}));
      if (res.ok && j?.result?.text) return { text: j.result.text, model };
      last = new PErr(`cf_whisper ${model} ${res.status}: ${JSON.stringify(j).slice(0, 200)}`,
        { code: res.status, kind: res.status === 401 || res.status === 403 ? "auth" : "error" });
    }
    throw last;
  },
};

IMPL.groq_whisper = {
  kind: "stt",
  async run(env, inp) {
    const key = env.GROQ_KEY;
    if (!key) throw new PErr("GROQ_KEY مش مضبوط", { kind: "no_key" });
    const { bytes, mime } = await audioInput(inp);
    const fd = new FormData();
    fd.append("file", new Blob([bytes], { type: mime }), "audio.mp3");
    fd.append("model", inp.model || "whisper-large-v3-turbo");
    fd.append("language", inp.language || "ar");
    // words=true: مواعيد الكلمات — بتحوّل فحص الصوت من طلب لكل سطر (١٠/دقيقة على
    // Groq) لنداء واحد على الحلقة كلها. الافتراضي نص بس، زي ما كان.
    fd.append("response_format", inp.words ? "verbose_json" : "json");
    if (inp.words) fd.append("timestamp_granularities[]", "word");
    fd.append("temperature", "0");
    const res = await fetch("https://api.groq.com/openai/v1/audio/transcriptions", {
      method: "POST", headers: { authorization: `Bearer ${key}` }, body: fd,
    });
    const j = await res.json().catch(() => ({}));
    if (!res.ok || !j.text) {
      throw new PErr(`groq_whisper ${res.status}: ${JSON.stringify(j).slice(0, 200)}`,
        { code: res.status, kind: res.status === 401 || res.status === 403 ? "auth" : "error" });
    }
    // words بترجع في extra — الـenvelope بيعدّي text/model/bytes/extra وبس
    if (inp.words) return { text: j.text, extra: { words: j.words || [] }, model: "whisper-large-v3-turbo" };
    return { text: j.text, model: "whisper-large-v3-turbo" };
  },
};

IMPL.gemini_audio = {
  kind: "stt",
  async run(env, inp) {
    const key = env.GEMINI_KEY;
    if (!key) throw new PErr("GEMINI_KEY مش مضبوط", { kind: "no_key" });
    const { bytes, mime } = await audioInput(inp);
    const res = await fetch(
      "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
      {
        method: "POST",
        headers: { "content-type": "application/json", "x-goog-api-key": key },
        body: JSON.stringify({
          contents: [{
            parts: [
              { text: "فرّغ الصوت ده حرفيًا بالعربي، من غير أي تعليق أو شرح." },
              { inlineData: { mimeType: mime, data: bytesToB64(bytes) } },
            ],
          }],
        }),
      }
    );
    const j = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new PErr(`gemini_audio ${res.status}: ${JSON.stringify(j).slice(0, 200)}`,
        { code: res.status, kind: res.status === 401 || res.status === 403 ? "auth" : "error" });
    }
    const text = (j?.candidates?.[0]?.content?.parts || []).map(p => p.text || "").join("").trim();
    if (!text) throw new PErr("gemini_audio: مفيش نص");
    return { text, model: "gemini-2.5-flash" };
  },
};

/* ---------- صور ---------- */
IMPL.cf_flux = {
  kind: "image",
  async run(env, inp) {
    const key = env.CF_AI_KEY, acct = env.CF_ACCOUNT;
    if (!key || !acct) throw new PErr("CF_AI_KEY/CF_ACCOUNT مش مضبوطين", { kind: "no_key" });
    if (!inp.prompt) throw new PErr("prompt مطلوب", { kind: "bad_input" });
    const res = await fetch(
      `https://api.cloudflare.com/client/v4/accounts/${acct}/ai/run/@cf/black-forest-labs/flux-1-schnell`,
      {
        method: "POST",
        headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
        body: JSON.stringify({ prompt: inp.prompt, steps: Number(inp.steps || 4) }),
      }
    );
    const j = await res.json().catch(() => ({}));
    if (!res.ok || !j?.result?.image) {
      throw new PErr(`cf_flux ${res.status}: ${JSON.stringify(j).slice(0, 200)}`,
        { code: res.status, kind: res.status === 401 || res.status === 403 ? "auth" : "error" });
    }
    return { bytes: b64ToBytes(j.result.image), contentType: "image/png", model: "flux-1-schnell" };
  },
};

IMPL.cf_sdxl = {
  kind: "image",
  async run(env, inp) {
    const key = env.CF_AI_KEY, acct = env.CF_ACCOUNT;
    if (!key || !acct) throw new PErr("CF_AI_KEY/CF_ACCOUNT مش مضبوطين", { kind: "no_key" });
    const res = await fetch(
      `https://api.cloudflare.com/client/v4/accounts/${acct}/ai/run/@cf/stabilityai/stable-diffusion-xl-base-1.0`,
      {
        method: "POST",
        headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
        body: JSON.stringify({ prompt: inp.prompt }),
      }
    );
    if (!res.ok) {
      throw new PErr(`cf_sdxl ${res.status}: ${(await res.text()).slice(0, 200)}`,
        { code: res.status, kind: res.status === 401 || res.status === 403 ? "auth" : "error" });
    }
    const bytes = new Uint8Array(await res.arrayBuffer());
    if (bytes.length < 1000) throw new PErr("cf_sdxl: صورة صغيرة", { kind: "error" });
    return { bytes, contentType: "image/png", model: "sdxl-base-1.0" };
  },
};

IMPL.hf_flux = {
  kind: "image",
  async run(env, inp) {
    const key = env.HF_KEY;
    if (!key) throw new PErr("HF_KEY مش مضبوط", { kind: "no_key" });
    const res = await fetch("https://api-inference.huggingface.co/models/black-forest-labs/FLUX.1-schnell", {
      method: "POST",
      headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
      body: JSON.stringify({ inputs: inp.prompt }),
    });
    if (!res.ok) {
      throw new PErr(`hf_flux ${res.status}: ${(await res.text()).slice(0, 200)}`,
        { code: res.status, kind: res.status === 401 || res.status === 403 ? "auth" : "error" });
    }
    return { bytes: new Uint8Array(await res.arrayBuffer()), contentType: res.headers.get("content-type") || "image/png", model: "FLUX.1-schnell" };
  },
};

/* ---------- صور: pollinations (بلا مفتاح، مستقل عن Cloudflare) ---------- */
IMPL.pollinations = {
  kind: "image",
  async run(env, inp) {
    const prompt = String(inp.prompt || "").trim();
    if (!prompt) throw new PErr("prompt مطلوب", { kind: "bad_input" });
    const w = Number(inp.width || 1024), h = Number(inp.height || 1024);
    const u = `https://image.pollinations.ai/prompt/${encodeURIComponent(prompt)}?width=${w}&height=${h}&nologo=true`;
    const r = await fetch(u, { headers: { "user-agent": "gce-orchestrator/1.0" } });
    if (!r.ok) {
      throw new PErr(`pollinations ${r.status}`, { code: r.status, kind: r.status === 429 ? "rate" : "error" });
    }
    const bytes = new Uint8Array(await r.arrayBuffer());
    if (bytes.length < 2000) throw new PErr("pollinations: صورة صغيرة", { kind: "error" });
    return { bytes, contentType: r.headers.get("content-type") || "image/jpeg", model: "pollinations" };
  },
};

/* ---------- تشغيل (dispatch) ---------- */
async function ghaDispatch(env, workflow, inp) {
  const key = env.GITHUB_KEY, repo = env.GH_REPO;
  if (!key || !repo) throw new PErr("GITHUB_KEY/GH_REPO مش مضبوطين", { kind: "no_key" });
  const res = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/${workflow}/dispatches`, {
    method: "POST",
    headers: {
      authorization: `Bearer ${key}`,
      accept: "application/vnd.github+json",
      "content-type": "application/json",
      "user-agent": "gce-orchestrator",
    },
    body: JSON.stringify({ ref: inp.ref || "main", inputs: inp.inputs || {} }),
  });
  if (res.status !== 204 && !res.ok) {
    const t = await res.text();
    throw new PErr(`gha ${workflow} ${res.status}: ${t.slice(0, 200)}`,
      { code: res.status, kind: res.status === 401 || res.status === 403 ? "auth" : "error" });
  }
  return { text: `اتشغّل ${workflow} على ${repo}`, workflow, repo, ref: inp.ref || "main" };
}

IMPL.gha_render = { kind: "dispatch", run: (env, inp) => ghaDispatch(env, inp.workflow || "render-episode.yml", inp) };
IMPL.gha_upload = { kind: "dispatch", run: (env, inp) => ghaDispatch(env, inp.workflow || "publish.yml", inp) };

async function n8nHook(env, inp) {
  const url = env.N8N_WEBHOOK;
  if (!url) throw new PErr("N8N_WEBHOOK مش مضبوط", { kind: "no_key" });
  const res = await fetch(url, {
    method: "POST",
    headers: { "content-type": "application/json", ...(env.N8N_TOKEN ? { authorization: `Bearer ${env.N8N_TOKEN}` } : {}) },
    body: JSON.stringify(inp),
  });
  if (!res.ok) throw new PErr(`n8n ${res.status}`, { code: res.status, kind: "error" });
  return { text: "n8n استلم", status: res.status };
}

IMPL.n8n_render = { kind: "dispatch", run: n8nHook };
IMPL.n8n_upload = { kind: "dispatch", run: n8nHook };

IMPL.hf_dataset = {
  kind: "dispatch",
  async run(env, inp) {
    const key = env.HF_KEY, repo = env.HF_REPO;
    if (!key || !repo) throw new PErr("HF_KEY/HF_REPO مش مضبوطين", { kind: "no_key" });
    // رفع ملف واحد عبر commit API — المسار جوه الريبو، والمحتوى base64.
    const path = inp.path;
    if (!path || !inp.content_b64) throw new PErr("path و content_b64 مطلوبين", { kind: "bad_input" });
    const res = await fetch(`https://huggingface.co/api/datasets/${repo}/commit/main`, {
      method: "POST",
      headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
      body: JSON.stringify({
        summary: inp.summary || `upload ${path}`,
        files: [{ path, content: inp.content_b64, encoding: "base64" }],
      }),
    });
    if (!res.ok) throw new PErr(`hf_dataset ${res.status}: ${(await res.text()).slice(0, 200)}`,
      { code: res.status, kind: res.status === 401 || res.status === 403 ? "auth" : "error" });
    return { text: `اترفع ${path} على ${repo}`, repo, path };
  },
};

/* ==================================================================== */
/* ٤) سلسلة الخطوة + قاطع الدورة                                        */
/* ==================================================================== */

const ready = (env, name) => {
  const p = PROVIDERS[name];
  if (!p) return false;
  return (p.needs || []).every(k => Boolean(env[k]));
};

async function ensureTables(env) {
  await env.DB.batch([
    env.DB.prepare(
      `CREATE TABLE IF NOT EXISTS step_runs (ts TEXT, request_id TEXT, step TEXT, provider TEXT, status TEXT, http_code INTEGER, ms INTEGER, bytes INTEGER, error TEXT)`
    ),
    env.DB.prepare(
      `CREATE TABLE IF NOT EXISTS provider_health (provider TEXT PRIMARY KEY, status TEXT, until_ts INTEGER, note TEXT, updated_at TEXT)`
    ),
  ]);
}

async function downSet(env) {
  try {
    const { results } = await env.DB.prepare(
      "SELECT provider FROM provider_health WHERE until_ts > ?"
    ).bind(nowMs()).all();
    return new Set((results || []).map(r => r.provider));
  } catch {
    return new Set();
  }
}

async function logStep(env, row) {
  try {
    await env.DB.prepare(
      `INSERT INTO step_runs (ts, request_id, step, provider, status, http_code, ms, bytes, error) VALUES (?,?,?,?,?,?,?,?,?)`
    ).bind(nowIso(), row.request_id || null, row.step, row.provider, row.status,
           row.http_code || null, row.ms || 0, row.bytes || 0, (row.error || "").slice(0, 300) || null).run();
  } catch { /* التسجيل ما يوقفش الطلب */ }
}

async function markDown(env, provider, kind, note) {
  const mins = kind === "auth" ? 30 : kind === "rate" ? 1 : 0;
  if (!mins) return;
  try {
    await env.DB.prepare(
      `INSERT INTO provider_health (provider, status, until_ts, note, updated_at) VALUES (?,?,?,?,?)
       ON CONFLICT(provider) DO UPDATE SET status=excluded.status, until_ts=excluded.until_ts, note=excluded.note, updated_at=excluded.updated_at`
    ).bind(provider, kind, nowMs() + mins * 60000, (note || "").slice(0, 200), nowIso()).run();
  } catch { /* ignore */ }
}

/**
 * بينفّذ الخطوة على أول مزوّد شغّال، ولو وقع يمشي على اللي بعده لوحده.
 * force_fail: قائمة مزوّدين نتعامل معاهم كأنهم واقعين — لإثبات الـfallback.
 */
async function runStep(env, step, input, opts = {}) {
  const def = STEPS[step];
  if (!def) throw new PErr(`خطوة غير معروفة: ${step}`, { kind: "bad_input" });
  const force = new Set(opts.force || []);
  const down = await downSet(env);
  const cache = {};
  const tried = [];

  for (const name of def.chain) {
    if (force.has(name)) { tried.push({ provider: name, status: "forced_fail" }); continue; }
    if (down.has(name)) { tried.push({ provider: name, status: "down" }); continue; }
    if (!ready(env, name)) { tried.push({ provider: name, status: "no_key" }); continue; }
    // مزوّد معروف إن توكنه مش بيسمح — منجربوش ونقول كده بصراحة بدل ما نحرق نداء على 403.
    if (PROVIDERS[name]?.status === "needs_token") { tried.push({ provider: name, status: "needs_token" }); continue; }
    const impl = IMPL[name];
    if (!impl) { tried.push({ provider: name, status: "not_implemented" }); continue; }
    if (PROVIDERS[name].kind === "local") { tried.push({ provider: name, status: "local_only" }); continue; }

    const t0 = nowMs();
    try {
      const out = await impl.run(env, input, { cache, step });
      const ms = nowMs() - t0;
      await logStep(env, {
        request_id: opts.request_id, step, provider: name, status: "ok", ms,
        bytes: out?.bytes ? out.bytes.length : (out?.text ? out.text.length : 0),
      });
      // `bump` كان بيتنادى في مسار /route بس. مسار /step — اللي البايبلاين كله
      // بيستخدمه — ماكانش بيعدّي على bump خالص، فكل استخدام الصوت/الصورة/التفريغ
      // كان مش محسوب. العدّاد لازم يتنادى من المسارين، وإلا الحقل شكله صح ومش
      // بيعمل حاجة.
      // مش بنبلعها: لو الـbump وقع بنطبع تحذير بدل ما يختفي.
      try {
        await bump(env, name, Number(out?.tokens || out?.usage?.total_tokens || 0),
                   "active", null);
      } catch (e) {
        console.warn(`[step] bump وقع لـ${name}: ${e}`);
      }
      return {
        step, provider: name, fallback: tried.length > 0, tried,
        ms, voice: out?.voice, model: out?.model, format: out?.format,
        text: out?.text, bytes: out?.bytes, contentType: out?.contentType,
        extra: out?.extra,
      };
    } catch (e) {
      const ms = nowMs() - t0;
      const kind = e.kind || "error";
      tried.push({ provider: name, status: kind, code: e.code || 0, error: String(e.message || e).slice(0, 200) });
      await logStep(env, {
        request_id: opts.request_id, step, provider: name, status: kind, http_code: e.code || 0,
        ms, error: String(e.message || e),
      });
      await markDown(env, name, kind, String(e.message || e));
      // fallback تلقائي: نكمّل على اللي بعده
    }
  }
  throw new PErr(`كل مزوّدين خطوة ${step} فشلوا`, { kind: "cascade_exhausted" });
}

/* ==================================================================== */
/* ٥) الـfetch handler                                                   */
/* ==================================================================== */

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const auth = request.headers.get("authorization") || "";
    // توكنين مقبولين: ROUTER_TOKEN (الأصلي، لسه شغّال زي ما هو) وORCH_TOKEN (توكن تشغيلي
    // للأوركسترا، محفوظ في الـvault). الاتنين أسرار Worker، مفيش ولا واحد في الكود.
    const tokenOk =
      (env.ROUTER_TOKEN && auth === `Bearer ${env.ROUTER_TOKEN}`) ||
      (env.ORCH_TOKEN && auth === `Bearer ${env.ORCH_TOKEN}`);
    if ((env.ROUTER_TOKEN || env.ORCH_TOKEN) && url.pathname !== "/health" && !tokenOk) {
      return json({ error: "unauthorized" }, 401);
    }

    if (request.method === "GET" && url.pathname === "/health") {
      const rows = await ledger(env).catch(() => []);
      let unattributed = [], unattributed_error = null;
      try {
        const un = await env.DB.prepare(
          "SELECT provider, calls, tokens FROM unattributed ORDER BY calls DESC"
        ).all();
        unattributed = un.results || [];
      } catch (e) {
        unattributed_error = String(e?.message || e);
      }
      return json({
        ok: true,
        build: BUILD,
        providers: rows.length,
        workers_ai: {
          models: CF_AI_MODELS,
          text_neurons_today: (await aiTextSpent(env)).neurons,
          row_model: (rows.find(r => r.provider === "cloudflare") || {}).model || null,
          key: Boolean(env.CF_AI_KEY),
          account: Boolean(env.CF_ACCOUNT),
          text_neuron_cap: AI_TEXT_CAP(env),
        },
        unattributed_total: unattributed.length,
        unattributed,
        unattributed_error,
        steps: Object.fromEntries(
          Object.entries(STEPS).map(([k, v]) => [k, v.chain.map(p =>
            `${p}:${ready(env, p) ? "ready" : "missing"}:${PROVIDERS[p]?.status || "unknown"}`)])
        ),
        ts: nowIso(),
      });
    }

    if (request.method === "GET" && url.pathname === "/ledger") {
      const rows = await ledger(env);
      // العرض بيعدّي على ledgerView: رقم منتهي الصلاحية مايتقراش كأنه حالي.
      // (التصفير نفسه بيفضل lazy في التسجيل — اللي اتغيّر هو اللي بيتقرا.)
      const t = nowMs();
      return json(rows.map(r => {
        const v = ledgerView(r, t);
        return {
          provider: r.provider, model: r.model, tier: r.task_tier, rank: r.quality_rank,
          quota: r.quota_tokens, used: v.used, used_stored: v.used_stored, status: r.status,
          remaining_pct: r.quota_tokens > 0 ? Math.round(100 * (1 - v.used / r.quota_tokens)) : null,
          reset_utc: v.reset_utc, reset_due: v.reset_due, reset_state: v.reset_state,
          card_required: !!r.card_required,
        };
      }));
    }

    if (request.method === "GET" && url.pathname === "/runs") {
      const limit = Math.min(Number(url.searchParams.get("limit") || 20), 100);
      try {
        const { results } = await env.DB.prepare(
          "SELECT ts, request_id, step, provider, status, http_code, ms, bytes, error FROM step_runs ORDER BY ts DESC LIMIT ?"
        ).bind(limit).all();
        return json({ count: (results || []).length, runs: results || [] });
      } catch (e) {
        return json({ error: String(e.message || e), runs: [] }, 500);
      }
    }

    if (request.method === "GET" && url.pathname === "/map") {
      const down = await downSet(env);
      return json({
        steps: Object.entries(STEPS).map(([id, v]) => ({
          id, label: v.label, kind: v.kind, note: v.note,
          chain: v.chain.map(p => ({ provider: p, kind: PROVIDERS[p]?.kind, status: PROVIDERS[p]?.status || "unknown",
                                     ready: ready(env, p), down: down.has(p) })),
        })),
        excluded: EXCLUDED,
      });
    }

    if (request.method === "POST" && url.pathname === "/route") {
      let inp = {};
      try { inp = await request.json(); } catch { return json({ error: "body لازم يكون JSON" }, 400); }
      if (!inp.prompt) return json({ error: "prompt مطلوب" }, 400);
      return json(await route(env, inp));
    }

    if (request.method === "POST" && url.pathname === "/step") {
      let body = {};
      try { body = await request.json(); } catch { return json({ error: "body لازم يكون JSON" }, 400); }
      const step = body.step;
      if (!STEPS[step]) return json({ error: `step مطلوب: ${Object.keys(STEPS).join(" | ")}` }, 400);
      await ensureTables(env);
      const requestId = body.request_id || crypto.randomUUID();
      try {
        const out = await runStep(env, step, body.input || {}, { force: body.force_fail || [], request_id: requestId });
        if (out.bytes) {
          return new Response(out.bytes, {
            status: 200,
            headers: {
              "content-type": out.contentType || "application/octet-stream",
              "x-gce-provider": out.provider,
              "x-gce-fallback": String(out.fallback),
              "x-gce-tried": JSON.stringify(out.tried.map(t => `${t.provider}:${t.status}`)),
              "x-gce-ms": String(out.ms),
              "x-gce-request-id": requestId,
              "content-disposition": `attachment; filename="${step}-${out.provider}.${(out.format || "bin").split("-")[0]}"`,
            },
          });
        }
        return json({
          ok: true, step, provider: out.provider, fallback: out.fallback, tried: out.tried,
          ms: out.ms, model: out.model, text: out.text, extra: out.extra, request_id: requestId,
        });
      } catch (e) {
        return json({ ok: false, step, error: String(e.message || e), kind: e.kind, request_id: requestId }, 502);
      }
    }

    // إثبات الـfallback في نداء واحد: بيجري الخطوة عادي، وبعدين بيجبر الأساسي يفشل.
    if (request.method === "POST" && url.pathname === "/selftest") {
      let body = {};
      try { body = await request.json(); } catch { /* اختياري */ }
      const step = body.step || "tts";
      const input = body.input || { text: "الطلمبة بتخر زيت لما الكوعة تبوظ." };
      await ensureTables(env);
      const primaryName = STEPS[step].chain[0];
      const r1 = await runStep(env, step, input, { request_id: `selftest-1-${Date.now()}` }).catch(e => ({ error: String(e.message || e), provider: null }));
      const r2 = await runStep(env, step, input, { force: [primaryName], request_id: `selftest-2-${Date.now()}` }).catch(e => ({ error: String(e.message || e), provider: null }));
      const brief = (r) => r.bytes
        ? { provider: r.provider, fallback: r.fallback, ms: r.ms, bytes: r.bytes.length, voice: r.voice, tried: r.tried }
        : r;
      return json({
        step,
        primary_expected: primaryName,
        run1: brief(r1),
        run2_forced_fail: brief(r2),
        pass: Boolean(r1.provider === primaryName && r2.provider && r2.provider !== primaryName && r2.fallback),
      });
    }

    return json({
      error: "not found",
      routes: ["GET /health", "GET /ledger", "GET /map", "GET /runs", "POST /route", "POST /step", "POST /selftest"],
    }, 404);
  },
};