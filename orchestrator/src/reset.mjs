/**
 * منطق تصفير الكوتة اليومية — في ملف لوحده عشان يتختبر بالكود الحقيقي.
 *
 * الحالات اللي في الإنتاج (مقروءة من /ledger مش من الذاكرة):
 *   reset_utc = '2026-12-29T00:00:00Z'  → تاريخ حقيقي (inferaft)
 *   reset_utc = '00:00'                 → نص مش تاريخ (github · cohere · cloudflare · openrouter)
 *   reset_utc = NULL                    → مفيش (groq · gemini · cerebras · mistral)
 *
 * `Date.parse('00:00')` = NaN، فشرط `if (!isNaN(reset) && now >= reset)` كان
 * ما بيتنفذش أبدًا للسبعة دول — يعني الكوتة اليومية بقت كوتة عمر، وأول ما يوصل
 * السقف المزوّد يقفل نهائي. ده كان أخطر من إن العدّاد ما بيتصفّرش.
 */

/** نص الساعة '00:00' مش تاريخ — بنعامله «كوتة يومية» ونحسب الريست بنفسنا. */
const CLOCK_ONLY = /^\d{1,2}:\d{2}$/;

/**
 * حالة الريست لصف:
 *   {kind:'iso', ms}  تاريخ صالح
 *   {kind:'daily'}    مفيش تاريخ (NULL أو '00:00') → كوتة يومية، الريست بيتحسب هنا
 *   {kind:'invalid'}  قيمة مش مفهومة → الصف مش شغال، وبيتعرض في /ledger
 */
export function resetState(resetUtc) {
  const s = String(resetUtc ?? '').trim();
  if (!s || CLOCK_ONLY.test(s)) return { kind: 'daily' };
  const ms = Date.parse(s);
  if (!isNaN(ms)) return { kind: 'iso', ms };
  return { kind: 'invalid' };
}

/** أول منتصف ليل UTC بعد اللحظة دي (ISO بلا كسور). */
export function nextMidnightUtc(ms) {
  const day = 86400000;
  const next = Math.floor(ms / day) * day + day;
  return new Date(next).toISOString().replace('.000Z', 'Z');
}

/**
 * قرار النداء الواحد: الكوتة اللي هتتخزن بعد النداء، والريست اللي هيتكتب.
 * - تاريخ حقيقي فات  → ابدأ بكوتة النهارده من جديد (used = tokens)
 * - تاريخ حقيقي جاي  → كمّل جمع
 * - مفيش تاريخ/ساعة   → الكوتة المخزنة مش معروف يومها، فبنبدأ بكوتة نضيفة ونختم
 *                       تاريخ حقيقي، عشان من أول نداء اليوم يبقى ليه مرجع
 * - قيمة غلط         → مانلمسش العدّاد (الصف مش شغال أصلاً في candidate)
 * - resetUtc صريح    → مسار الـ4xx (depleted): بيحط تاريخه ومابيتصفّرش
 */
export function planBump({ used, resetUtc, tokens, nowMs, explicitReset }) {
  const usedN = Number(used || 0);
  const tok = Number(tokens || 0);
  const st = resetState(resetUtc);
  if (explicitReset) {
    const resetMs = Date.parse(explicitReset);
    const due = !isNaN(resetMs) && nowMs >= resetMs;
    return { used: due ? tok : usedN + tok, reset: explicitReset, state: 'iso' };
  }
  if (st.kind === 'iso') {
    if (nowMs >= st.ms) return { used: tok, reset: nextMidnightUtc(nowMs), state: 'iso' };
    return { used: usedN + tok, reset: null, state: 'iso' };
  }
  if (st.kind === 'daily') return { used: tok, reset: nextMidnightUtc(nowMs), state: 'daily' };
  return { used: usedN + tok, reset: null, state: 'invalid' };
}

/**
 * الكوتة اللي الفحص (candidate) يشوفها. لازم تتفق مع planBump وإلا الصف يعلق:
 * لو candidate شاف ٩٩٩٩٩٩ ورفض النداء، مش هيحصل bump، ومش هيتصفّر أبدًا.
 * - قيمة غلط      → null (الصف مش شغال)
 * - تاريخ فات أو  → 0 (الريست مستحق)
 *   مفيش تاريخ
 * - تاريخ جاي     → العدّاد زي ما هو
 */
export function effectiveUsed({ used, resetUtc, nowMs }) {
  const st = resetState(resetUtc);
  if (st.kind === 'invalid') return null;
  if (st.kind === 'daily') return 0;
  return nowMs >= st.ms ? 0 : Number(used || 0);
}

/**
 * عرض الصف في `/ledger` — **القراءة مبتعدّيش رقم منتهي الصلاحية.**
 *
 * العيب اللي بيقفله: التصفير lazy (بيحصل عند أول نداء للمزوّد)، فالقراءة الساعة
 * 00:05Z كانت بترجّع رقم أمس مع `reset_utc` فات. وكيل بيقرا الرقم ده بيقرر
 * «الكوتة خلصت» ويأجّل شغل ممكن يمشي — والعداد نفسه كان سليم.
 *
 * القاعدة: لما الريست مستحق (تاريخ فات، أو مفيش تاريخ = كوتة يومية) → `used = 0`
 * و`reset_utc` يتقدّم لأول منتصف ليل جاي. **القيمة المخزّنة زي ما هي** في
 * `used_stored`، والتسجيل يفضل lazy — اللي اتغيّر هو العرض بس.
 */
export function ledgerView(row, nowMs) {
  const raw = row.reset_utc ?? row.resetUtc ?? null;
  const stored = Number(row.used_tokens ?? row.used ?? 0);
  const st = resetState(raw);
  const eff = effectiveUsed({ used: stored, resetUtc: raw, nowMs });
  const due = st.kind === 'daily' || (st.kind === 'iso' && nowMs >= st.ms);
  return {
    used: eff === null ? stored : eff,
    used_stored: stored,
    reset_utc: due ? nextMidnightUtc(nowMs) : raw,
    reset_due: due,
    reset_state: st.kind,
  };
}
