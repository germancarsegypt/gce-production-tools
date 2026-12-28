/**
 * اختبار تصفير الكوتة اليومية — على الكود الحقيقي (src/reset.mjs) مش على نسخة منه.
 *
 * الحالات جاية من الإنتاج نفسه (/ledger): '00:00' · NULL · تاريخ ISO.
 * الفحص اللي مصدره نفس المصدر اللي بيتحقق منه مش فحص — عشان كده القيم دي
 * مكتوبة هنا صريحة، والاختبار بيفشل لو الكود عدّى صف قيمته غلط بصمت.
 *
 *   node test/reset.test.mjs     → PASS / exit 0
 */
import { resetState, effectiveUsed, planBump, nextMidnightUtc } from "../src/reset.mjs";

const NOW = Date.parse("2026-12-28T09:30:00Z");
const CAP = 200000;
const NEAR = CAP - 1;
let fails = 0;
const check = (name, cond, extra = "") => {
  console.log(`  ${cond ? "PASS" : "FAIL"}  ${name}${extra ? "  — " + extra : ""}`);
  if (!cond) fails++;
};

console.log("١) صف بـreset_utc='00:00' (github · cohere · cloudflare · openrouter)");
{
  const used = effectiveUsed({ used: NEAR, resetUtc: "00:00", nowMs: NOW });
  check("الفحص بيشوفه صفر مش ١٩٩٩٩٩", used === 0, `used=${used}`);
  const p = planBump({ used: NEAR, resetUtc: "00:00", tokens: 300, nowMs: NOW });
  check("بعد النداء العدّاد اتصفّر", p.used === 300, `used=${p.used}`);
  check("وreset_utc بقى تاريخ ISO حقيقي", !isNaN(Date.parse(p.reset)), `reset=${p.reset}`);
  check("والتاريخ هو منتصف الليل الجاي", p.reset === "2026-12-29T00:00:00Z", p.reset);
}

console.log("٢) صف بـreset_utc=NULL (groq · gemini · cerebras · mistral)");
{
  const used = effectiveUsed({ used: NEAR, resetUtc: null, nowMs: NOW });
  check("الفحص بيشوفه صفر", used === 0, `used=${used}`);
  const p = planBump({ used: NEAR, resetUtc: null, tokens: 500, nowMs: NOW });
  check("العدّاد اتصفّر واتختم بتاريخ", p.used === 500 && !isNaN(Date.parse(p.reset)),
        `used=${p.used} reset=${p.reset}`);
}

console.log("٣) صف بتاريخ حقيقي فات (inferaft قبل الريست)");
{
  const p = planBump({ used: 9000, resetUtc: "2026-12-27T00:00:00Z", tokens: 300, nowMs: NOW });
  check("اتصفّر", p.used === 300, `used=${p.used}`);
  check("واتقدّم لمنتصف الليل الجاي", p.reset === "2026-12-29T00:00:00Z", p.reset);
}

console.log("٤) صف بتاريخ حقيقي لسه جاي (inferaft دلوقتي)");
{
  const u = effectiveUsed({ used: 100, resetUtc: "2026-12-29T00:00:00Z", nowMs: NOW });
  const p = planBump({ used: 100, resetUtc: "2026-12-29T00:00:00Z", tokens: 300, nowMs: NOW });
  check("الفحص بيشوف العدّاد زي ما هو", u === 100, `used=${u}`);
  check("والنداء بيجمّع مش بيصفّر", p.used === 400, `used=${p.used}`);
  check("ومابيغيّرش تاريخ الريست", p.reset === null, `reset=${p.reset}`);
}

console.log("٥) صف بقيمة غلط — البوابة: مايعدّيش بصمت");
{
  const u = effectiveUsed({ used: 5, resetUtc: "يلا بينا", nowMs: NOW });
  check("الصف مش شغال (null) مش رقم", u === null, `used=${u}`);
  check("وحالته معلنة invalid", resetState("يلا بينا").kind === "invalid");
  const u2 = effectiveUsed({ used: 5, resetUtc: "2026-13-45T99:99:99Z", nowMs: NOW });
  check("تاريخ مستحيل برضه invalid", u2 === null, `used=${u2}`);
}

console.log("٦) منتصف الليل UTC");
{
  check("٠٩:٣٠ → اليوم اللي بعده", nextMidnightUtc(NOW) === "2026-12-29T00:00:00Z", nextMidnightUtc(NOW));
  const midnight = Date.parse("2026-12-28T00:00:00Z");
  check("بالظبط منتصف الليل → اللي بعده", nextMidnightUtc(midnight) === "2026-12-29T00:00:00Z",
        nextMidnightUtc(midnight));
}

console.log("٧) مسار الـ4xx (depleted): بيحط تاريخه ومابيتصفّرش في نفس النداء");
{
  const p = planBump({ used: 100, resetUtc: null, tokens: 300, nowMs: NOW,
                       explicitReset: "2026-12-29T09:30:00Z" });
  check("العدّاد بيجمّع", p.used === 400, `used=${p.used}`);
  check("والتاريخ اللي اتحط هو اللي جه", p.reset === "2026-12-29T09:30:00Z", p.reset);
}

console.log(fails ? `\nFAIL — ${fails} حالة` : "\nPASS — كل حالات الإنتاج متغطية");
process.exit(fails ? 1 : 0);
