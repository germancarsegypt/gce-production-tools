#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تعارض جوّه الصف الواحد: الرقم المسجّل × الرقم اللي مكتوب بالحروف في نصه.

`check_numbers_source` بتجمع أرقام كل المصادر في «كيس» وتسأل: الرقم موجود؟
فلو ١٧٨٠ مسجّل في `numbers.csv`، الكيس بيعدّي — **وهي مش عارفة إن السطر
بيقول ١٧٠٨**. البوابة دي بتقارن الصف بنفسه: القيمة المسجّلة × الرقم في نص الادعاء
اللي جنبها.

    python3 tools/check_numbers_csv.py <ep_dir> [<ep_dir> ...]

**مكانه `tools/` مش `gates/` لحد ما البارسر يوصل:** بيستورد
`gates/check_numbers_source.py` (فيه `numbers_in_line` · `strip_idioms` ·
`unit_variants`)، والملف ده **مش في الريبو** — لسه في `gates/INVENTORY_DEBT.txt`.
بوابة في `gates/` مابتشتغلش أسوأ من مفيش بوابة، فبيستنى هناك. أول ما البارسر
يوصل: ينقل لـ`gates/`، يتضاف لـ`SUITE_RENDER.txt` جنب `check_numbers_source`،
وياخد اختباره السلبي.

الأعمدة: `value` (أو `number`) للرقم المسجّل · `claim` (أو `text`) لنص الادعاء ·
`line` (أو `card`) للتعريف. العمودين لازم يكونوا موجودين — الصف اللي مالوش رقم
أو مالوش نص بيتعدّى بصمت مش عدّى، بيتقال.

كود الخروج: ٠ كل صف مطابق · ٣ فيه تعارض · ٢ مدخل ناقص (مفيش numbers.csv ·
مفيش عمود · البارسر مش في الريبو).
"""
import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'gates'))
AR = '٠١٢٣٤٥٦٧٨٩'


def _parser():
    """بارسر الأرقام من `check_numbers_source.py` — نسخة واحدة، مش نسختين.

    غيابه = مش قادر (٢) مش عدّى: من غير بارسر مفيش مقارنة، والبوابة اللي بتعدّي
    من غير مقارنة هي اللي بنحاربها.
    """
    try:
        import check_numbers_source as g  # noqa: F401
    except Exception:
        return None
    need = ('numbers_in_line', 'strip_idioms', 'unit_variants')
    if not all(hasattr(g, n) for n in need):
        return None
    return g


def to_num(text):
    text = ''.join(str(AR.index(c)) if c in AR else c for c in (text or ''))
    text = text.replace('٫', '.')
    m = re.search(r'\d+(?:\.\d+)?', text)
    return float(m.group(0)) if m else None


def col(row, *names):
    for n in names:
        v = (row.get(n) or '').strip()
        if v:
            return v
    return ''


def check_file(path, g):
    bad, skipped = [], []
    with open(path, encoding='utf-8-sig') as f:
        for i, row in enumerate(csv.DictReader(f), 2):
            value = to_num(col(row, 'value', 'number'))
            claim = col(row, 'claim', 'text')
            ident = col(row, 'line', 'card') or str(i)
            if value is None or not claim:
                skipped.append((ident, 'مالوش رقم أو مالوش نص'))
                continue
            nums = g.numbers_in_line(g.strip_idioms(claim))
            if not nums:
                continue
            hit = any(abs(n - value) < 0.001
                      or value in g.unit_variants(n) or n in g.unit_variants(value)
                      for n in nums)
            if not hit:
                bad.append({'id': ident, 'value': value, 'claim': claim[:90],
                            'parsed': nums})
    return bad, skipped


def main():
    eps = [x for x in sys.argv[1:] if not x.startswith('-')]
    if not eps:
        print('الاستخدام: check_numbers_csv.py <ep_dir> [...]')
        return 2
    g = _parser()
    if g is None:
        print('MISSING_INPUT: مفيش check_numbers_source.py في gates/ — البارسر اللي '
              'بيقرا الرقم من النص مش في الريبو. من غيره مفيش مقارنة، ومفيش حكم.')
        return 2
    total, files = 0, 0
    for ep in eps:
        p = os.path.join(ep.rstrip('/'), 'numbers.csv')
        if not os.path.exists(p):
            print('MISSING_INPUT: مفيش %s — صفر صف مفحوص مش PASS' % p)
            return 2
        files += 1
        bad, skipped = check_file(p, g)
        name = os.path.basename(ep.rstrip('/'))
        print('== %s: %d تعارض · %d صف مش متقارن' % (name, len(bad), len(skipped)))
        for b in bad:
            print('   سطر %s: المسجل %s · النص بيقول %s · %s'
                  % (b['id'], b['value'], b['parsed'], b['claim']))
        for s in skipped[:6]:
            print('   ? سطر %s: %s' % (s[0], s[1]))
        total += len(bad)
    print('المجموع: %d تعارض في %d حلقة' % (total, files))
    if total:
        print('FAIL: الرقم المسجّل مش الرقم اللي في نصه — الاثنين في نفس الصف')
        return 3
    print('PASS: كل رقم مسجّل مطابق للرقم اللي في نصه')
    return 0


if __name__ == '__main__':
    sys.exit(main())
