#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مقارنة صوتين على نفس السكربت — «أحسن بكام»، مش «الرقم كام».

**ليه:** رقم WER لوحده مالوش معنى («٣١٫٦٪ كتير ولا قليل؟»). المقارنة اللي ليها
معنى: نفس الحلقة، نفس النص، صوتين مختلفين — الفرق بينهم هو الإجابة.

**وشرطها:** بصمة السكربت لازم تكون واحدة. رقمين محسوبين على نصين مختلفين الفرق
بينهم فرق نص، مش فرق صوت.

    python3 tools/wer_compare.py --a achird.json --b edge.json

كود الخروج: ٠ تمت المقارنة · ٣ سكربتات مختلفة أو إيصال ناقص · ٢ استخدام غلط.
"""
import argparse
import io
import json
import os
import sys


def load(path):
    try:
        d = json.load(io.open(path, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return None, 'الإيصال مش مقروء (%s): %s' % (path, e)
    if not isinstance(d, dict) or d.get('wer') is None:
        return None, 'الإيصال مالوش رقم WER: %s' % path
    return d, None


def pct(x):
    return '—' if x is None else '%.1f%%' % (float(x) * 100)


def per_line(d):
    return {int(r.get('card') or 0): r.get('wer') for r in (d.get('rows') or [])
            if r.get('card') is not None}


def main():
    ap = argparse.ArgumentParser(description='صوتين على نفس السكربت')
    ap.add_argument('--a', required=True, help='إيصال الصوت الأول (JSON من wer --out)')
    ap.add_argument('--b', required=True, help='إيصال الصوت التاني')
    ap.add_argument('--name-a', default='A')
    ap.add_argument('--name-b', default='B')
    ap.add_argument('--skip', default='',
                    help='أرقام سطور مستثناة (مفصولة بفاصلة) — النص اتغيّر بين النسختين')
    ap.add_argument('--json', default='', help='تقرير المقارنة JSON')
    a = ap.parse_args()
    da, ea = load(a.a)
    if ea:
        print(ea, file=sys.stderr)
        return 2
    db, eb = load(a.b)
    if eb:
        print(eb, file=sys.stderr)
        return 2
    sa, sb = da.get('script_sha256'), db.get('script_sha256')
    if not sa or not sb:
        print('GATE: إيصال من غير بصمة سكربت — مش هقارن رقمين مش عارف على أي نص اتحسبوا',
              file=sys.stderr)
        return 3
    if sa != sb:
        print('GATE: السكربت مختلف (%s مقابل %s) — الفرق بين الرقمين فرق نص مش فرق صوت'
              % (sa[:12], sb[:12]), file=sys.stderr)
        return 3
    skip = {int(x) for x in __import__('re').findall(r'\d+', a.skip or '')}
    print('نفس السكربت: %s · %s سطر · %s%s'
          % (sa[:12], da.get('lines'), da.get('model'),
             (' · مستثنى: ' + '،'.join(map(str, sorted(skip)))) if skip else ''))
    for nm, d in ((a.name_a, da), (a.name_b, db)):
        print('%-8s %s%s' % (nm, pct(d.get('wer')),
                             '' if d.get('num_norm') else '  (بدون تطبيع)'))
    delta = float(da['wer']) - float(db['wer'])
    if skip:
        # الرقم الكلي بيبقى غلط لو السطور اللي نصها مختلف داخلة فيه — بنعيد
        # الحساب على السطور المشتركة بس، من صفوف الإيصال.
        la_all, lb_all = per_line(da), per_line(db)
        keep = [n for n in sorted(set(la_all) & set(lb_all)) if n not in skip
                and la_all[n] is not None and lb_all[n] is not None]
        if keep:
            # المتوسط الموزون بعدد كلمات كل سطر مش متاح من الإيصال؛ بنستخدم
            # متوسط السطور ونقول إنه كده.
            wa = sum(la_all[n] for n in keep) / len(keep)
            wb = sum(lb_all[n] for n in keep) / len(keep)
            print('على %d سطر مشترك (متوسط السطور، مش موزون بالكلمات):' % len(keep))
            print('%-8s %s' % (a.name_a, pct(wa)))
            print('%-8s %s' % (a.name_b, pct(wb)))
            delta = wa - wb
            da, db = dict(da, wer=wa), dict(db, wer=wb)
    better = a.name_b if delta > 0 else a.name_a
    print('الفرق: %+.1f نقطة %s' % (delta * 100, ('لصالح ' + better) if abs(delta) >= 0.0005 else '— متعادل'))
    la, lb = per_line(da), per_line(db)
    common = [n for n in sorted(set(la) & set(lb)) if n not in skip]
    diffs = [(la[n] - lb[n], n) for n in common if la[n] is not None and lb[n] is not None]
    if diffs:
        diffs.sort()   # الأصغر = الصوت الأول أحسن فيه
        a_better = [(n, d) for d, n in diffs if d < -0.005][:3]
        b_better = [(n, d) for d, n in reversed(diffs) if d > 0.005][:3]
        if a_better:
            print('%s أحسن في: ' % a.name_a
                  + ' · '.join('سطر %d (%.0f نقطة)' % (n, -d * 100) for n, d in a_better))
        if b_better:
            print('%s أحسن في: ' % a.name_b
                  + ' · '.join('سطر %d (%.0f نقطة)' % (n, d * 100) for n, d in b_better))
    if a.json:
        with io.open(a.json, 'w', encoding='utf-8') as f:
            json.dump({'script_sha256': sa, 'a': {'name': a.name_a, 'wer': da['wer']},
                       'b': {'name': a.name_b, 'wer': db['wer']},
                       'delta': delta, 'better': better if abs(delta) >= 0.0005 else None,
                       'per_line': [{'card': n, 'a': la[n], 'b': lb[n]} for n in common]},
                      f, ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
