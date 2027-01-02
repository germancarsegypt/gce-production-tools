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
    ap.add_argument('--not-gates', default='gates/INVENTORY_NOT_GATES.txt',
                    help='أسماء في جرد البوكس ومش بوابات (أداة تشخيص) — بتتشال من الجرد بسبب مكتوب')
    ap.add_argument('--renames', default='gates/INVENTORY_RENAMES.txt',
                    help='اسم على البوكس → اسم في الريبو. الاسم القديم بيتحسب موجود لو الجديد موجود')
    # ملفات الاختبار السلبي. البوابة مغطّاة لو اسمها ظاهر في كود واحد منهم على
    # الأقل — والتعدد مقصود: فيه أكتر من طقم (بوابات النشر في gates_selftest،
    # وباقي البوابات في gate_selftest)، والافتراض إن فيه ملف واحد كان بيعلّم
    # البوابات الجديدة «مش متجرّبة» وهي متجرّبة.
    ap.add_argument('--write-debt', action='store_true',
                    help='أعد كتابة ملف الدين من الجرد (المصدر واحد: CSV + gates/)')
    ap.add_argument('--harness', nargs='+',
                    default=['tools/gate_selftest.py', 'tools/gates_selftest.py'],
                    help='ملفات الاختبار السلبي — البوابة اللي مش متجرّبة إنها بترفض مش بوابة')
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
    # اسم في الجرد ومش بوابة (أداة تشخيص): بيتشال من الجرد بسبب مكتوب، مش بيتساب
    # يعدّ دين للأبد. اللي مش مكتوب هنا بيفضل دين.
    not_gates = {}
    if os.path.isfile(a.not_gates):
        for line in open(a.not_gates, encoding='utf-8'):
            t = line.split('#')[0].strip()
            if not t:
                continue
            nm, _, why = t.partition('|')
            not_gates[nm.strip()] = why.strip() or 'مش بوابة'
    dropped = sorted(n for n in box if n in not_gates)
    for n in dropped:
        box.pop(n, None)
    # اسم على البوكس واسمه في الريبو مختلف: البوابة واحدة، والاسم القديم مش دين.
    renames = {}
    if os.path.isfile(a.renames):
        for line in open(a.renames, encoding='utf-8'):
            t = line.split('#')[0].strip()
            if not t:
                continue
            old, _, new = t.partition('|')
            if old.strip() and new.strip():
                renames[old.strip()] = new.strip()
    have = set(f for f in os.listdir(a.gates)
               if f.endswith('.py') and not f.startswith('test_'))
    # البوابة ممكن تكون انتقلت لبرّه gates/ (زي source_gate.py → tools/source_gate.py).
    # الاسم الجديد بيتحسب موجود لو ملفه موجود في الريبو، مش في gates/ بس — وإلا
    # البوابة المنتقلة تفضل محسوبة دين للأبد، والرقم يقول «ناقصة» وهي شغالة.
    _repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _in_repo(p):
        return bool(p) and os.path.isfile(os.path.join(_repo_root, p))

    moved_as = {n: renames[n] for n in box
                if n not in have and (renames.get(n) in have or _in_repo(renames.get(n)))}
    missing = [n for n in box if n not in have and n not in moved_as]
    debt = read_debt(a.debt)

    new = sorted(set(missing) - set(debt))
    cleared = sorted(set(debt) - set(missing))
    present = sorted(set(n for n in box if n in have) | set(moved_as))
    print('جرد البوكس: %d بوابة · في الريبو: %d · ناقصة: %d · الدين المكتوب: %d'
          % (len(box), len(present), len(missing), len(debt)))
    # رقم واحد للدين. أي رقم تاني بيتقاس بتعريف تاني، وأي رقمين لنفس الحاجة
    # بيخلّوا الناس تفتكر الشغل خلص وهو لسه. التعريف مطبوع جنب الرقم.
    print('  الدين = (بوابات البوكس) − (اللي في الريبو) = %d − %d = %d'
          % (len(box), len(present), len(missing)))
    if dropped:
        print('  مش بوابات (اتشالت من الجرد بسبب): %s' % '، '.join(dropped[:6]))
    if moved_as:
        print('  اتنقلت باسم تاني: %s' % '، '.join('%s→%s' % (k, v) for k, v in list(moved_as.items())[:6]))
    if present:
        print('  موجودة: %s' % '، '.join(present[:8]) + (' …' if len(present) > 8 else ''))
    # الشرط التالت: بوابة في الريبو واختبارها السلبي مش موجود. البوابة اللي مش
    # متجرّبة إنها بترفض مش بوابة — دي ملف بيطبع PASS. (٣١ ديسمبر: الحاجة دي هي
    # اللي خلت check_claims تنفع تتقال عليها بوابة بعد ما جرّبناها على الملف المزحلق.)
    untested = []
    # «مذكور في تعليق» مش «متجرّب». بنشيل سطور التعليق وبنسأل: اسم البوابة
    # ظاهر في كود الـharness فعلًا؟ (نداء · استيراد · ثابت) — مش في شرح.
    htxt = ''
    seen = []
    for h in a.harness:
        if os.path.isfile(h):
            seen.append(h)
            htxt += ''.join(l for l in open(h, encoding='utf-8')
                            if not l.lstrip().startswith('#'))
    if not seen:
        print('MISSING_INPUT: مفيش ملف اختبار سلبي (%s) — مش قادر أقول بوابة متجرّبة'
              % '، '.join(a.harness), file=sys.stderr)
        return 2
    untested = sorted(f for f in have if f not in htxt)
    if a.write_debt:
        # الدين بيتولّد، مابيتكتبش بإيد. اللي بيكتبه بإيد بيعدّل الرقم من غير ما
        # يعدّل الواقع، والرقم اللي بيتحرك من مكانه مابيتقاسش.
        head = ('# بوابات على خط الإنتاج ومش في الريبو — دين مكتوب، والقايمة بتنقص مش بتطول.\n'
                '# الرقم = عدد الأسماء اللي تحت = عدد بوابات جرد البوكس اللي مالهاش ملف في gates/.\n'
                '# الملف ده **متولّد**: tools/gates_inventory.py --write-debt\n')
        with open(a.debt, 'w', encoding='utf-8') as f:
            f.write(head)
            for n in sorted(missing):
                f.write(n + '\n')
        print('اتكتب %s: %d اسم' % (a.debt, len(missing)))
        return 0
    problems = []
    if new:
        problems.append('ناقصة ومش في الدين (%d): %s' % (len(new), '، '.join(new[:8])))
    if cleared:
        problems.append('في الدين واتنقلت للريبو (%d): %s — شيلها من %s'
                        % (len(cleared), '، '.join(cleared[:8]), a.debt))
    if untested:
        problems.append('في الريبو واختبارها السلبي مش موجود (%d): %s — أضف الحالة في %s'
                        % (len(untested), '، '.join(untested[:8]), ' أو '.join(a.harness)))
    if problems:
        for p in problems:
            print('FAIL: ' + p)
        return 3
    print('OK: الجرد مطابق للدين — مفيش بوابة اختفت من غير ما تتكتب، والدين مابيطولش، '
          'وكل بوابة في الريبو ليها اختبار سلبي')
    return 0


if __name__ == '__main__':
    sys.exit(main())
