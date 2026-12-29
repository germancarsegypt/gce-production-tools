#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""قياس: كل مرحلة في السلسلة — لو مدخلها مش موجود، بتوقف ولا بتعدّي؟

الطريقة: الفيكستشرات بتتبني زي السلسلة بالظبط، وبعدها لكل مرحلة كل مسار بيانات
في أمرها بيتبدّل بمسار مش موجود، والمرحلة بتتشغّل. **رجعت ٠ = بوابة بتعدّي على
مدخل ناقص** (أو أداة قرارها بيترمي).

    python3 tools/input_audit.py            # كل المراحل
    python3 tools/input_audit.py --only wer,text_gate
    python3 tools/input_audit.py --probe "python3 -c pass"   # اختبار الأمر نفسه

كود الخروج: ٠ = كل المراحل وقفت · ٣ = فيه مرحلة عدّت على مدخل مش موجود.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import suite as SU  # noqa: E402

GONE = '/tmp/مدخل-مش-موجود-xyz'


def run_stage(cmd, data_prefixes, timeout=30):
    """بيشغّل الأمر بعد ما يبدّل كل مسار بيانات بمسار مش موجود."""
    c2, swapped = [], 0
    for i, x in enumerate(cmd):
        s = str(x)
        if i and any(s.startswith(p) for p in data_prefixes) and os.path.exists(s):
            c2.append(GONE)
            swapped += 1
        else:
            c2.append(x)
    if not swapped:
        return None, 'مفيش مسار بيانات في الأمر'
    try:
        p = subprocess.run(c2, capture_output=True, text=True, timeout=timeout, cwd=SU.REPO)
        tail = ((p.stdout + p.stderr).strip().splitlines() or [''])[-1][:70]
        return p.returncode, tail
    except subprocess.TimeoutExpired:
        return 'TIMEOUT', ''


def audit(only=None, timeout=30):
    d = tempfile.mkdtemp(prefix='inputaudit-')
    clip, png, lines, src = SU.fixtures(os.path.join(d, 'in'))
    prefixes = [d, os.path.join(SU.REPO, 'queue')]
    rows = []
    for name, cmd, consumed, produced in SU.chain(d, clip, png, lines, src):
        if not consumed or (only and name not in only):
            continue
        rc, tail = run_stage(cmd, prefixes, timeout)
        rows.append({'stage': name, 'rc': rc, 'last': tail,
                     'passes_on_missing': rc == 0})
    return rows


def main():
    ap = argparse.ArgumentParser(description='كل مرحلة: بتوقف لو مدخلها مش موجود؟')
    ap.add_argument('--only', default='')
    ap.add_argument('--probe', default='', help='اختبر أمر واحد بدل السلسلة')
    ap.add_argument('--timeout', type=int, default=30)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    if a.probe:
        # الأمر بيتشغّل زي ما هو — الغرض اختبار التصنيف نفسه
        p = subprocess.run(a.probe.split(), capture_output=True, text=True,
                           timeout=a.timeout, cwd=SU.REPO)
        rc, tail = p.returncode, ((p.stdout + p.stderr).strip().splitlines() or [''])[-1][:60]
        bad = rc == 0
        print('%s → rc=%s%s' % (a.probe, rc, '   ⚠ عدّى' if bad else ''))
        return 3 if bad else 0
    only = {x.strip() for x in a.only.split(',')} if a.only else None
    rows = audit(only, a.timeout)
    bad = [r for r in rows if r['passes_on_missing']]
    if a.json:
        print(json.dumps({'rows': rows, 'stages': len(rows), 'passing': len(bad)},
                         ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print('%-22s %-8s %s%s' % (r['stage'], r['rc'], r['last'],
                                       '   ⚠ عدّى' if r['passes_on_missing'] else ''))
        print('\n%d مرحلة بمدخل · عدّت على مدخل مش موجود: %d' % (len(rows), len(bad)))
        for r in bad:
            print('   ⚠ %s' % r['stage'])
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
