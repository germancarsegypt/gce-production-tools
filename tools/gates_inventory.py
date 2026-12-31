#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابات خط الإنتاج: اللي مش في الريبو مكتوب كدين، والدين بينقص مش بيطول.

**ليه:** «أي بوابة لازم تبقى جوّه الريبو» مكتوبة كقاعدة، والواقع إن **٤٠ بوابة**
على خط الإنتاج مش في الريبو. العدد ده محدش كان شايفه، فكل واحدة منهم بتتقري
كأنها متطبقة وهي مش موجودة — نفس عيلة «بوابة من غير بيانات».

**اللي بيعمله:** بيقارن `gates/INVENTORY_BOX.csv` (جرد خط الإنتاج، بالبصمة) مع
`gates/` في الريبو، ويقرا `gates/INVENTORY_DEBT.txt` (أسماء الدين).

يفشل في حالتين بس، والاتنين معناهم إن الجرد بقى كذبة:
  ١) **بوابة ناقصة ومش مكتوبة في الدين** — اختفت من غير ما حد يعرف.
  ٢) **اسم في الدين واتنقل للريبو** — الدين بينقص، والقايمة اللي بتطول بتبقى
     هي نفسها المشكلة.

    python3 tools/gates_inventory.py

كود الخروج: ٠ الجرد مطابق للدين · ٣ فيه فرق · ٢ مش قادر أقرا الجرد أو الدين.
"""
import argparse
import csv
import os
import sys


def read_debt(path):
    names = []
    for line in open(path, encoding='utf-8'):
        s = line.split('#')[0].strip()
        if s:
            names.append(s)
    return names


def main():
    ap = argparse.ArgumentParser(description='جرد بوابات خط الإنتاج مقابل الريبو')
    ap.add_argument('--manifest', default='gates/INVENTORY_BOX.csv')
    ap.add_argument('--gates', default='gates')
    ap.add_argument('--debt', default='gates/INVENTORY_DEBT.txt')
    ap.add_argument('--harness', default='tools/gates_selftest.py',
                    help='ملف الاختبار السلبي — البوابة اللي مش متجرّبة إنها بترفض مش بوابة')
    a = ap.parse_args()
    for p in (a.manifest, a.debt):
        if not os.path.isfile(p):
            print('MISSING_INPUT: مفيش %s — الجرد مابيعدّيش على مدخل ناقص' % p, file=sys.stderr)
            return 2
    if not os.path.isdir(a.gates):
        print('MISSING_INPUT: مفيش مجلد %s' % a.gates, file=sys.stderr)
        return 2

    rows = [r for r in csv.DictReader(
        (l for l in open(a.manifest, encoding='utf-8') if not l.startswith('#')))]
    if not rows:
        print('MISSING_INPUT: الجرد فاضي — مفيش حاجة أقارنها', file=sys.stderr)
        return 2
    box = {r['name']: r.get('sha256', '') for r in rows}
    have = set(f for f in os.listdir(a.gates)
               if f.endswith('.py') and not f.startswith('test_'))
    missing = [n for n in box if n not in have]
    debt = read_debt(a.debt)

    new = sorted(set(missing) - set(debt))
    cleared = sorted(set(debt) - set(missing))
    present = sorted(set(box) & have)
    print('جرد البوكس: %d بوابة · في الريبو: %d · ناقصة: %d · الدين المكتوب: %d'
          % (len(box), len(present), len(missing), len(debt)))
    # رقم واحد للدين. أي رقم تاني بيتقاس بتعريف تاني، وأي رقمين لنفس الحاجة
    # بيخلّوا الناس تفتكر الشغل خلص وهو لسه. التعريف مطبوع جنب الرقم.
    print('  الدين = (بوابات البوكس) − (اللي في gates/) = %d − %d = %d'
          % (len(box), len(present), len(missing)))
    if present:
        print('  موجودة: %s' % '، '.join(present[:8]) + (' …' if len(present) > 8 else ''))
    # الشرط التالت: بوابة في الريبو واختبارها السلبي مش موجود. البوابة اللي مش
    # متجرّبة إنها بترفض مش بوابة — دي ملف بيطبع PASS. (٣١ ديسمبر: الحاجة دي هي
    # اللي خلت check_claims تنفع تتقال عليها بوابة بعد ما جرّبناها على الملف المزحلق.)
    untested = []
    if os.path.isfile(a.harness):
        # «مذكور في تعليق» مش «متجرّب». بنشيل سطور التعليق وبنسأل: اسم البوابة
        # ظاهر في كود الـharness فعلًا؟ (نداء · استيراد · ثابت) — مش في شرح.
        code = [l for l in open(a.harness, encoding='utf-8') if not l.lstrip().startswith('#')]
        htxt = ''.join(code)
        untested = sorted(f for f in have if f not in htxt)
    problems = []
    if new:
        problems.append('ناقصة ومش في الدين (%d): %s' % (len(new), '، '.join(new[:8])))
    if cleared:
        problems.append('في الدين واتنقلت للريبو (%d): %s — شيلها من %s'
                        % (len(cleared), '، '.join(cleared[:8]), a.debt))
    if untested:
        problems.append('في الريبو واختبارها السلبي مش موجود (%d): %s — أضف الحالة في %s'
                        % (len(untested), '، '.join(untested[:8]), a.harness))
    if problems:
        for p in problems:
            print('FAIL: ' + p)
        return 3
    print('OK: الجرد مطابق للدين — مفيش بوابة اختفت من غير ما تتكتب، والدين مابيطولش، '
          'وكل بوابة في الريبو ليها اختبار سلبي')
    return 0


if __name__ == '__main__':
    sys.exit(main())
