#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""قايمة الأرقام الثابتة في البوابات — المقاسات والمدد اللي بتتحكم من غير ما تتقاس.

**ليه:** ليلة ٣٠–٣١ ديسمبر خمس بوابات حكموا غلط لأن فيهم رقم محفور: قصّة
١٠٨٠×١٩٢٠ على فيديو أفقي، مدة افتتاحية ٣٫٤٤ على رندرر مش بيرسمها، أرضية بتريت
واحدة لكل مقاس. المشكلة مش الرقم — المشكلة إنه **مش مكتوب في مكان تشوفه**.

**اللي بيعمله:** بيقرا ثوابت الموديول في كل بوابة ويصنّفها:
  - **مقاس** — رقم بيشبه مقاس فريم (1080 · 1920 · 720 · 1280 · 1150 · 1000 …)
  - **مدة** — عدد ثواني صغير (أقل من ١٠)
  - **حد** — أي رقم تاني (نسبة · عتبة · وزن)

`--strict` بيفشل لو فيه **رقم مقاس مش مذكور في `gates/CONSTANTS_ALLOW.txt` بسبب
مكتوب** — الرقم المسموح لازم يكون له سبب (تخطيط كارت معروف · نسبة تصميم)، واللي
مالوش سبب يتحوّل لقياس من الحاجة نفسها (RULES 71).

    python3 tools/gate_constants_scan.py            # القايمة
    python3 tools/gate_constants_scan.py --strict    # يرفض المقاسات غير المبرَّرة

كود الخروج: ٠ تمام · ٣ فيه مقاس بلا سبب (strict) · ٢ مش قادر أقرا البوابات.
"""
import argparse
import os
import re
import sys

GEOMETRY = {360, 420, 480, 540, 720, 1000, 1080, 1150, 1280, 1440, 1920, 2160, 3840}
# إسناد مفرد أو متعدد: `W, H = 1080, 1920` — التاني كان بيتفّوت، وأهم مقاس
# في الريبو (مقاس الشورت) مكتوب بالشكل ده.
CONST = re.compile(r'^([A-Z][A-Z0-9_]{0,30}(?:\s*,\s*[A-Z][A-Z0-9_]{0,30})*)\s*=\s*(.+)$')
NUM = re.compile(r'(?<![\w.])(\d+(?:\.\d+)?)(?![\w.])')


TIME_HINT = ('S', 'SEC', 'DUR', 'LEN', 'GAP', 'AGE', 'TIMEOUT', 'WAIT')


def classify(name, nums):
    """نوع الثابت من اسمه وأرقامه — الرقم لوحده مش كفاية (0.6 نسبة مش ٠٫٦ ث)."""
    if any(n in GEOMETRY for n in nums):
        return 'مقاس'
    if any(h in name for h in TIME_HINT) and any(isinstance(n, float) and 0 < n < 60 for n in nums):
        return 'مدة'
    return 'حد'


def read_allow(path):
    out = {}
    if os.path.isfile(path):
        for line in open(path, encoding='utf-8'):
            s = line.split('#', 1)
            key = s[0].strip()
            why = s[1].strip() if len(s) > 1 else ''
            if key:
                out[key] = why
    return out


def scan(gates_dir):
    rows = []
    for f in sorted(os.listdir(gates_dir)):
        if not f.endswith('.py') or f.startswith('test_'):
            continue
        path = os.path.join(gates_dir, f)
        for i, line in enumerate(open(path, encoding='utf-8', errors='replace'), 1):
            m = CONST.match(line.rstrip())
            if not m:
                continue
            names = [x.strip() for x in m.group(1).split(',')]
            rhs = m.group(2)
            if rhs.startswith(('"', "'", '{', 'os.', 'None', 'True', 'False')):
                continue
            if 're.compile' in rhs or 're.' in rhs:
                continue          # تعبير نمطي مش ثابت رقمي
            nums = []
            for tok in NUM.findall(rhs):
                v = float(tok)
                nums.append(int(v) if v == int(v) else v)
            if not nums:
                continue
            for name in names:
                rows.append({'gate': f, 'const': name,
                             'value': rhs.split('#')[0].strip()[:40],
                             'kind': classify(name, nums), 'line': i})
    return rows


def main():
    ap = argparse.ArgumentParser(description='الأرقام الثابتة في البوابات')
    ap.add_argument('--gates', default='gates')
    ap.add_argument('--allow', default='gates/CONSTANTS_ALLOW.txt')
    ap.add_argument('--strict', action='store_true')
    a = ap.parse_args()
    if not os.path.isdir(a.gates):
        print('MISSING_INPUT: مفيش %s' % a.gates, file=sys.stderr)
        return 2
    rows = scan(a.gates)
    if not rows:
        print('MISSING_INPUT: مفيش ثوابت رقمية — الفحص مش قادر يقيس', file=sys.stderr)
        return 2
    allow = read_allow(a.allow)
    geo = [r for r in rows if r['kind'] == 'مقاس']
    unexplained = [r for r in geo if '%s:%s' % (r['gate'], r['const']) not in allow]
    by_gate = {}
    for r in rows:
        by_gate.setdefault(r['gate'], []).append(r)
    for g in sorted(by_gate, key=lambda k: (-len([x for x in by_gate[k] if x['kind'] == 'مقاس']), k)):
        items = by_gate[g]
        marks = []
        for r in items:
            tag = r['kind']
            if r['kind'] == 'مقاس':
                key = '%s:%s' % (g, r['const'])
                tag = 'مقاس' + (' (مسموح)' if key in allow else ' **بلا سبب**')
            marks.append('%s=%s [%s]' % (r['const'], r['value'], tag))
        print('%-28s %s' % (g, ' · '.join(marks)))
    print('-- %d ثابت · %d مقاس · %d مقاس بلا سبب مكتوب'
          % (len(rows), len(geo), len(unexplained)))
    if unexplained and a.strict:
        for r in unexplained:
            print('FAIL %s:%d %s=%s — مقاس بلا سبب في %s'
                  % (r['gate'], r['line'], r['const'], r['value'], a.allow))
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
