#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""القاموس المتولّد ومصدره — لازم يقولوا نفس الكلام.

`lexicon_ar.json` ملف متولّد من `lexicon/terms_master.csv` + `lexicon/wrong_forms.csv`.
أول ما الاتنين يختلفوا، القاموس اللي البوابة بتقراه مش القاموس اللي في المصدر:
مصطلح اتضاف في الـCSV ومش في الـJSON (مش بيتحقق)، أو اتشال من الـCSV وفضل في
الـJSON (بيتحقق بقاعدة اتلغت)، أو `blocking` اتغيّر في واحد بس.

الفحص ده بيقارن، مابيولّدش. المولّد نفسه مش في الريبو — ودي حاجة مكتوبة في
`docs/OPEN_DEBT.md`.

    python3 tools/lexicon_consistency.py

كود الخروج: ٠ مطابق · ٣ فيه فرق · ٢ مدخل ناقص.
"""
import argparse
import csv
import json
import os
import sys


def read_terms(path):
    rows = list(csv.DictReader(open(path, encoding='utf-8-sig')))
    return [r['المصطلح'].strip() for r in rows if (r.get('المصطلح') or '').strip()]


def read_wrong(path):
    out = {}
    for r in csv.DictReader(open(path, encoding='utf-8-sig')):
        w = (r.get('الشكل الغلط') or '').strip()
        if w:
            out[w] = (r.get('blocking') or 'true').strip().lower() != 'false'
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lexicon', default='lexicon_ar.json')
    ap.add_argument('--terms', default='lexicon/terms_master.csv')
    ap.add_argument('--wrong', default='lexicon/wrong_forms.csv')
    a = ap.parse_args()
    for p in (a.lexicon, a.terms, a.wrong):
        if not os.path.isfile(p):
            print('MISSING_INPUT: مفيش %s — مفيش حاجة أقارنها' % p, file=sys.stderr)
            return 2
    d = json.load(open(a.lexicon, encoding='utf-8'))
    jt = [t.get('term', '').strip() for t in (d.get('terms') or [])]
    ct = read_terms(a.terms)
    jf = {f.get('wrong', '').strip(): (f.get('blocking', True) is not False)
          for f in (d.get('forbidden') or [])}
    cf = read_wrong(a.wrong)
    bad = []
    if jt != ct:
        only_csv = [x for x in ct if x not in set(jt)]
        only_json = [x for x in jt if x not in set(ct)]
        if only_csv or only_json:
            bad.append('المصطلحات مش نفس المجموعة — في الـCSV بس: %d · في الـJSON بس: %d %s'
                       % (len(only_csv), len(only_json), (only_csv or only_json)[:4]))
        else:
            bad.append('نفس المصطلحات بترتيب مختلف — الترتيب هو ترتيب البناء')
    if set(jf) != set(cf):
        bad.append('الممنوع مش نفس المجموعة — CSV بس: %s · JSON بس: %s'
                   % (sorted(set(cf) - set(jf))[:4], sorted(set(jf) - set(cf))[:4]))
    for k in sorted(set(cf) & set(jf)):
        if cf[k] != jf[k]:
            bad.append('blocking مختلف على «%s»: CSV %s · JSON %s' % (k, cf[k], jf[k]))
    counts = (('terms_count', len(jt)), ('forbidden_count', len(jf)),
              ('blocking_count', sum(1 for v in jf.values() if v)))
    for k, real in counts:
        if k in d and int(d[k]) != real:
            bad.append('%s في الملف %s والحقيقي %d — رقم مطمّن' % (k, d[k], real))
    if bad:
        print('REFUSED: القاموس المتولّد مش مطابق لمصدره (%d فرق)' % len(bad))
        for b in bad[:12]:
            print('  - %s' % b)
        return 3
    print('OK: القاموس مطابق لمصدره — %d مصطلح · %d ممنوع · %d مانع'
          % (len(jt), len(jf), sum(1 for v in jf.values() if v)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
