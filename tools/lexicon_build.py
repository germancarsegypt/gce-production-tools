#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يبني `lexicon_ar.json` من `lexicon/terms_master.csv` + `lexicon/wrong_forms.csv`.

    python3 tools/lexicon_build.py                 # يبني في مكانه
    python3 tools/lexicon_build.py --check         # يبني في الذاكرة ويقارن، مش بيكتب
    python3 tools/lexicon_build.py --out /tmp/x.json

**ليه هنا:** القاموس كان بيتولّد بأداة بره الريبو، فالمصدر والملف بعدوا عن بعض
والملف اتصلّح بإيد مرتين. المولّد جوه الريبو = المصدر والملف والمولّد والقارن في
مكان واحد.

**`blocking` من البيانات بس.** مفيش قايمة أسماء في الكود ترجّع القرار: العمود
`blocking` في `wrong_forms.csv` هو القرار، ولو ناقص أو مش true/false الأداة بتقف
وتقول السطر — مش بتخمّن.

كود الخروج: ٠ اتكتب/مطابق · ٣ الملف المتولّد مش مطابق للمصدر (--check) · ٢ مدخل ناقص.
"""
import argparse
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def build(lex_dir, out=None):
    """(القاموس، قايمة المشاكل) — المشاكل مش استثناءات: كل صف بايظ بيتسمّى."""
    problems = []
    terms = []
    p = os.path.join(lex_dir, 'terms_master.csv')
    if not os.path.isfile(p):
        return None, ['MISSING_INPUT: مفيش %s' % p]
    with open(p, encoding='utf-8-sig') as f:
        for i, r in enumerate(csv.DictReader(f), 2):
            t = (r.get('المصطلح') or '').strip()
            if not t:
                problems.append('terms_master.csv سطر %d: مصطلح فاضي' % i)
                continue
            terms.append({
                'term': t,
                'shakl': (r.get('الشكل المشكّل') or '').strip(),
                'status': (r.get('الحالة') or '').strip(),
                'note': (r.get('ملاحظة') or '').strip(),
                'meaning': (r.get('المعنى') or '').strip(),
                'english': (r.get('English') or '').strip(),
                'source': (r.get('المصدر') or '').strip(),
            })
    forbidden = []
    p = os.path.join(lex_dir, 'wrong_forms.csv')
    if not os.path.isfile(p):
        return None, ['MISSING_INPUT: مفيش %s' % p]
    with open(p, encoding='utf-8-sig') as f:
        for i, r in enumerate(csv.DictReader(f), 2):
            w = (r.get('الشكل الغلط') or '').strip()
            if not w:
                continue
            _b = (r.get('blocking') or '').strip().lower()
            if _b not in ('true', 'false'):
                # مش بنفترض «مانع» ولا «تنبيه»: الصف بيقول، ولو مابيقولش بنقف.
                problems.append('wrong_forms.csv سطر %d «%s»: blocking = %r '
                                '(المسموح true/false)' % (i, w, r.get('blocking')))
                continue
            forbidden.append({
                'wrong': w,
                'primary': re.split(r'\s*[\(/]\s*', w)[0].strip(),
                'blocking': (_b == 'true'),
                'right': (r.get('الصح') or '').strip(),
                'note': (r.get('ملاحظة') or '').strip(),
                # العمود اسمه «المصدر» في المصدر الحالي و«مصدر التصحيح» في القديم.
                'source': ((r.get('المصدر') or r.get('مصدر التصحيح') or '')).strip(),
            })
    d = {'version': 2, 'built_from': ['terms_master.csv', 'wrong_forms.csv'],
         'terms_count': len(terms), 'forbidden_count': len(forbidden),
         'blocking_count': sum(1 for f in forbidden if f['blocking']),
         'terms': terms, 'forbidden': forbidden}
    return d, problems


def dump(d):
    s = io.StringIO()
    json.dump(d, s, ensure_ascii=False, indent=1)
    return s.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lex-dir', default=os.path.join(REPO, 'lexicon'))
    ap.add_argument('--out', default=os.path.join(REPO, 'lexicon_ar.json'))
    ap.add_argument('--check', action='store_true',
                    help='ابني في الذاكرة وقارن بالملف — من غير كتابة')
    a = ap.parse_args()
    d, problems = build(a.lex_dir)
    if d is None or problems:
        print('REFUSED: القاموس مابنفعش يتولّد من المصدر ده (%d مشكلة)' % len(problems))
        for x in problems[:12]:
            print('  - %s' % x)
        return 2
    new = dump(d)
    if a.check:
        if not os.path.isfile(a.out):
            print('MISSING_INPUT: مفيش %s أقارن بيه' % a.out)
            return 2
        cur = open(a.out, encoding='utf-8').read()
        if cur.strip() != new.strip():
            print('REFUSED: %s مش مطابق للمصدر — شغّل البناء' % a.out)
            return 3
        print('OK: البناء مطابق للملف — %d مصطلح · %d ممنوع · %d مانع'
              % (d['terms_count'], d['forbidden_count'], d['blocking_count']))
        return 0
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write(new)
    print('اتبنى: %s — %d مصطلح · %d ممنوع · %d مانع'
          % (a.out, d['terms_count'], d['forbidden_count'], d['blocking_count']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
