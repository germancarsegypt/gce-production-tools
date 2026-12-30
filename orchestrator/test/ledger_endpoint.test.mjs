/**
 * اختبار نقطة النهاية `GET /ledger` نفسها — مش الدالة بس.
 *
 * **ليه:** جولة ٤٦ صلّحت العرض في `ledgerView` واختبرته. بس الاختبار ده على الدالة،
 * ومش بيمنع إن حد يرجّع الصفوف الخام من الـhandler تاني (زي ما كانت). الاختبار ده
 * بينادي `fetch()` الحقيقي على `env.DB` مزيّف وبيقرا الـJSON اللي بيرجع للعميل —
 * يعني بيمسك العيب من المكان اللي المستهلك بيشوفه.
 *
 *   node test/ledger_endpoint.test.mjs   → PASS / exit 1
 */
import worker from "../src/index.mjs";

const NOW = Date.now();
const past = new Date(NOW - 36 * 3600 * 1000).toISOString().replace(".000Z", "Z");
const future = new Date(NOW + 36 * 3600 * 1000).toISOString().replace(".000Z", "Z");

const ROWS = [
  // صف متزوّر: ٥٠٠٠ مستخدم وريست فات — نفس اللي كان بيضلّل الوكلاء.
  { provider: "cloudflare", model: "m", task_tier: 1, quality_rank: 40, quota_tokens: 1000000,
    used_tokens: 5000, status: "active", reset_utc: past, card_required: 0 },
  // ريست في المستقبل — الرقم مايتلمسش.
  { provider: "gemini", model: "g", task_tier: 3, quality_rank: 6, quota_tokens: 200000,
    used_tokens: 5000, status: "active", reset_utc: future, card_required: 0 },
  // كوتة يومية (NULL) — العرض صفر وريست محسوب.
  { provider: "groq", model: "q", task_tier: 1, quality_rank: 10, quota_tokens: 500000,
    used_tokens: 1220, status: "active", reset_utc: null, card_required: 0 },
];

const env = {
  ROUTER_TOKEN: "t0ken",
  DB: {
    prepare(sql) {
      return {
        bind: () => ({
          first: async () => ROWS[0],
          run: async () => ({ meta: { changes: 1 } }),
          all: async () => ({ results: ROWS }),
        }),
        first: async () => ROWS[0],
        all: async () => ({ results: ROWS }),
        run: async () => ({ meta: { changes: 1 } }),
        sql,
      };
    },
  },
};

let fails = 0;
const check = (name, cond, extra = "") => {
  console.log(`  ${cond ? "PASS" : "FAIL"}  ${name}${extra ? "  — " + extra : ""}`);
  if (!cond) fails++;
};

const res = await worker.fetch(
  new Request("https://router.example/ledger", { headers: { authorization: "Bearer t0ken" } }),
  env,
);
const body = await res.json();
const by = Object.fromEntries(body.map((r) => [r.provider, r]));

console.log("١) /ledger: الصف اللي ريسته فات");
check("HTTP 200", res.status === 200, `status=${res.status}`);
check("used = ٠ (مش ٥٠٠٠)", by.cloudflare?.used === 0, `used=${by.cloudflare?.used}`);
check("المخزّن زي ما هو (5000)", by.cloudflare?.used_stored === 5000, `stored=${by.cloudflare?.used_stored}`);
check("reset_utc اتقدّم لبكرة", typeof by.cloudflare?.reset_utc === "string" &&
      Date.parse(by.cloudflare.reset_utc) > NOW, by.cloudflare?.reset_utc);
check("remaining_pct = 100", by.cloudflare?.remaining_pct === 100, `${by.cloudflare?.remaining_pct}`);

console.log("٢) /ledger: الصف اللي ريسته في المستقبل");
check("used = ٥٠٠٠ زي ما هو", by.gemini?.used === 5000, `used=${by.gemini?.used}`);
check("reset_utc مااتغيّرش", by.gemini?.reset_utc === future, by.gemini?.reset_utc);
check("remaining_pct محسوب من ٥٠٠٠", by.gemini?.remaining_pct === 98, `${by.gemini?.remaining_pct}`);

console.log("٣) /ledger: الكوتة اليومية (NULL)");
check("used = ٠", by.groq?.used === 0, `used=${by.groq?.used}`);
check("reset_utc محسوب", typeof by.groq?.reset_utc === "string" &&
      Date.parse(by.groq.reset_utc) > NOW, by.groq?.reset_utc);

console.log("٤) الحماية: من غير توكن مفيش قراءة");
const noauth = await worker.fetch(new Request("https://router.example/ledger"), env);
check("401", noauth.status === 401, `status=${noauth.status}`);

console.log(fails ? `\nFAIL — ${fails} حالة` : "\nPASS — نقطة النهاية بترجّع أرقام صالحة");
process.exit(fails ? 1 : 0);
