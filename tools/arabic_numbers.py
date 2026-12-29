#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""أرقام مكتوبة بالعربي → قيمة. عشان نتحقق من سكريبت بيتكلم.

    python3 tools/arabic_numbers.py "الارتفاع كان ألف وأربعمية وخمسة وتمانية مللى"
    → [{'text': 'ألف وأربعمية وخمسة وتمانية', 'value': 1488, 'kind': 'int'}]

**ليه ده موجود:** السكريبت بيتكتب بالكلام، والأرقام فيه كلمات («ألف وأربعمية وخمسة
وتمانية»)، مش أرقام. أي فحص بيدوّر على `1488` في النص مش هيلاقي حاجة — فالغلط في الرقم
بيمشي من غير ما أي أداة تشوفه.

الوحدات المدعومة: آحاد · عشرات · مئات · آلاف · ملايين (بصيغ المذكر والمؤنث والمثنى:
«ألفين» · «ميتين» · «تلاتمية» · «خمسمية» · «سبعمية» · «تمانية»). الفاصلة العشرية:
«فاصلة» أو «٫» أو «.». الكلمات المتصلة بـ«و» بتتجمع («خمسمية وتمانية» = 508).
"""
import re
import sys

ONES = {
    'واحد': 1, 'واحدة': 1, 'اتنين': 2, 'اثنين': 2, 'إتنين': 2, 'تون': 2,
    'تلاتة': 3, 'ثلاثة': 3, 'تلات': 3, 'اربعة': 4, 'أربعة': 4, 'اربعه': 4,
    'خمسة': 5, 'خمس': 5, 'ستة': 6, 'ست': 6, 'سبعة': 7, 'سبع': 7,
    'تمانية': 8, 'ثمانية': 8, 'تمانيه': 8, 'تسعة': 9, 'تسع': 9,
    # المركّب من ١١ لـ١٩ بصيغته العامية — «ستاشر» مش «ستة عشر». التفريغ الآلي
    # بيكتبها أرقام والسكربت بيكتبها كده، فمن غيرها المقارنة بتعدّها غلطة نطق.
    'حداشر': 11, 'احداشر': 11, 'إحداشر': 11, 'اتناشر': 12, 'اثناشر': 12,
    'تلتاشر': 13, 'تلاتاشر': 13, 'تلاتعشر': 13, 'اربعطاشر': 14, 'أربعتاشر': 14,
    'رمتاشر': 14, 'ارمتعاشر': 14, 'خمستاشر': 15, 'خمسطاشر': 15,
    'ستاشر': 16, 'سطاشر': 16, 'سبعتاشر': 17, 'تمنتاشر': 18, 'تمنتعشر': 18,
    'تسعتاشر': 19, 'تسعتعشر': 19,
}
TENS = {
    'عشرة': 10, 'عشر': 10, 'عشرين': 20, 'تلاتين': 30, 'ثلاثين': 30, 'تلاتيين': 30,
    'اربعين': 40, 'أربعين': 40, 'خمسين': 50, 'ستين': 60, 'سبعين': 70,
    'تمانين': 80, 'ثمانين': 80, 'تسعين': 90,
}
HUNDREDS = {
    'مية': 100, 'مئة': 100, 'مائة': 100, 'ميتين': 200, 'مئتين': 200,
    'تلاتمية': 300, 'ثلاثمائة': 300, 'ربعمية': 400, 'أربعمية': 400, 'اربعمية': 400,
    'خمسمية': 500, 'خمسمائة': 500, 'ستمية': 600, 'ستمائة': 600,
    'سبعمية': 700, 'سبعمائة': 700, 'تمانيةمية': 800, 'ثمانمائة': 800,
    'تسعمية': 900, 'تسعمائة': 900,
}
SCALES = {
    'ألف': 1000, 'الف': 1000, 'آلاف': 1000, 'الاف': 1000,
    'ألفين': 2000, 'الفين': 2000,
    'مليون': 1000000, 'مليونين': 2000000, 'ملايين': 1000000, 'مليونات': 1000000,
}
ALL_WORDS = {}
for d in (ONES, TENS, HUNDREDS, SCALES):
    ALL_WORDS.update(d)

DECIMAL_WORDS = {'فاصلة', 'فاصله', 'نقطة', 'نقطه'}
UNIT_WORDS = {
    'مللى': 'مم', 'مللي': 'مم', 'مم': 'مم', 'سم': 'سم', 'متر': 'م', 'م': 'م',
    'كيلو': 'كجم', 'كجم': 'كجم', 'كيلوجرام': 'كجم', 'لتر': 'لتر',
    'حصان': 'حصان', 'نيوتن': 'نيوتن', 'ثانية': 'ث', 'ثواني': 'ث', 'ث': 'ث',
    'لفة': 'لفة', 'سي': 'سي سي', 'سي سي': 'سي سي', 'كم': 'كم',
}
CONNECT = {'و', 'ثم', 'كام', 'كام؟'}

NUMWORD = re.compile(r'[^\s،.؛:!؟()\[\]]+')


def _clean(tok):
    return tok.strip('«»"\'.,،؛:!؟؟')


def _variants(w):
    """نفس الكلمة بكتابات تانية: «خمسه» = «خمسة» · «ميه» = «مية» · «وتسعه» = «تسعة»."""
    out = [w]
    if w.endswith('ه'):
        out.append(w[:-1] + 'ة')
    if w.endswith('ة'):
        out.append(w[:-1] + 'ه')
    if w.startswith('و') and len(w) > 2:
        out.extend(_variants(w[1:]))
    return out


def _lookup(w):
    """الكلمة في أي جدول — ومعاها احتمال إنها متصلة بـ«و» (وأربعمية · وخمسة)."""
    for v in _variants(w):
        if v in ALL_WORDS:
            return ALL_WORDS[v], 'num'
    if w in DECIMAL_WORDS:
        return None, 'dec'
    return None, None


def words_to_number(tokens):
    """قايمة كلمات → (القيمة أو None, عدد الكلمات اللي اتاكلت).

    «ألف وأربعمية وخمسة وتمانية» = 1488 · «ألفين ومية وتسعين» = 2190 ·
    «ستة آلاف وتلاتمية واتنين وتلاتين» = 6332.
    """
    total, current, used, seen_any = 0, 0, 0, False
    for tok in tokens:
        w = _clean(tok)
        if not w or w in CONNECT:
            used += 1
            continue
        if w in DECIMAL_WORDS:
            break
        val, kind = _lookup(w)
        if kind == 'dec':
            break
        # مصري: الوحدة قبل العشرة («خمسة وتمانين» = 85 · «اتنين وتلاتين» = 32)
        if w.startswith('و') and w[1:] in TENS and 0 < current <= 9:
            current += TENS[w[1:]]
            seen_any = True
            used += 1
            continue
        # عشرتين ورا بعض = رقمين، مش مجموع: «سبعين وتمانين» = ٧٠ و٨٠، مش ١٥٠.
        # (الوحدة قبل العشرة «خمسة وتمانين» = ٨٥ لازم تفضل تتحسب — الفرق إن
        # اللي قبلها هنا عشرات مش آحاد.)
        if val is not None and val >= 10 and 10 <= current < 100:
            break
        if kind is None:
            if re.fullmatch(r'[0-9٠-٩]+', w):
                current += int(w.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')))
                seen_any = True
                used += 1
                continue
            break
        if val >= 1000:                     # مقياس: ألف · ألفين · آلاف · مليون
            if val == 2000:
                total += (current or 1) * 1000 if current else 2000
            elif val == 2000000:
                total += (current or 1) * 1000000 if current else 2000000
            else:
                total += (current or 1) * val
            current = 0
        else:
            current += val
        seen_any = True
        used += 1
    if not seen_any:
        return None, 0
    return total + current, used


def parse(text):
    """كل الأرقام في النص — أرقام صريحة أو مكتوبة بالكلام — بالوحدة اللي بعدها لو موجودة."""
    toks = text.split()
    out, i = [], 0
    while i < len(toks):
        w = _clean(toks[i])
        # رقم صريح (عربي-هندي أو لاتيني) — ممكن يكون عشري
        m = re.fullmatch(r'([0-9٠-٩]+(?:[.,٫][0-9٠-٩]+)?)', w)
        if m:
            val = float(m.group(1).translate(str.maketrans('٠١٢٣٤٥٦٧٨٩٫', '0123456789.')))
            unit = _unit_after(toks, i + 1)
            out.append({'text': w, 'value': val, 'kind': 'digits', 'unit': unit})
            i += 1
            continue
        # «وعشرين» و«خمسميه» مش في الجدول حرفيًا — بيتعرفوا من `_lookup` بالبدائل.
        # قبل كده `parse` مكانش بيبدأ رقم غير من كلمة في الجدول، فـ«وعشرين» لوحدها
        # كانت بتطلع «مفيش رقم».
        if _lookup(w)[1] == 'num':
            # نجمع أطول سلسلة أرقام بالكلام متصلة بـ«و»
            j, value = i, None
            span = []
            while j < len(toks):
                v, used = words_to_number(toks[j:])
                if v is None:
                    break
                span = toks[j:j + used]
                value = v
                j += used
                if j < len(toks) and _clean(toks[j]) in DECIMAL_WORDS:
                    dec_v, dec_used = words_to_number(toks[j + 1:])
                    if dec_v is not None:
                        digits = len(str(dec_v))
                        value = value + dec_v / (10 ** digits)
                        span += toks[j:j + 1 + dec_used]
                        j += 1 + dec_used
                break
            if value is not None:
                unit = _unit_after(toks, j)
                out.append({'text': ' '.join(span), 'value': value,
                            'kind': 'words', 'unit': unit})
                i = j
                continue
        i += 1
    return out


def _unit_after(toks, i):
    while i < len(toks):
        w = _clean(toks[i])
        if not w or w in CONNECT:
            i += 1
            continue
        return UNIT_WORDS.get(w)
    return None


CASES = [
    ('الارتفاع كان ألف وأربعمية وخمسة وتمانين مللى.', 1485),
    ('اتعملت منها ألفين ومية وتسعين عربية.', 2190),
    ('من صفر لمية في سبعة فاصلة سبعة ثانية.', 7.7),
    ('والسعة كانت ستة آلاف وتلاتمية واتنين وتلاتين سي سي.', 6332),
    ('والقوة كانت ميتين وخمسين حصان.', 250),
    ('والطول كان خمسة آلاف وخمسمية وأربعين مللي.', 5540),
    ('والوزن كان ألفين وأربعمية وخمسة وسبعين كيلو.', 2475),
    ('العرض كان ألف وتسعمية وخمسين مللى.', 1950),
    ('العزم كان خمسمية نيوتن على ألفين وتمانية لفة.', 500),
    ('استهلاك ١٤٫٥ لتر لكل مية كيلو.', 14.5),
]


def self_test():
    bad = 0
    for text, want in CASES:
        got = [f['value'] for f in parse(text)]
        ok = any(abs(v - want) < 1e-6 for v in got)
        if not ok:
            bad += 1
        print('%s %-52s متوقع %-8s طلع %s'
              % ('PASS' if ok else 'FAIL', text[:50], want, got))
    print('PASS: كل الحالات عدّت' if not bad else 'فشل %d حالة' % bad)
    return 0 if not bad else 4


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--self-test':
        return self_test()
    text = ' '.join(sys.argv[1:]) if len(sys.argv) > 1 else sys.stdin.read()
    found = parse(text)
    if not found:
        print('مفيش أرقام في النص')
        return 1
    for f in found:
        v = f['value']
        v = int(v) if float(v).is_integer() else v
        print('%s = %s%s  (%s)' % (f['text'], v, (' ' + f['unit']) if f['unit'] else '',
                                   f['kind']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
