#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يبني `vo/durations.csv` من ملفات الـwav — الوصلة بين حلقة الشرائط والرندر.

`render30.py` بيقرا `vo/durations.csv` ومحدش بيكتبه. يعني بعد ما `vo-shard` يطلّع ٤١
ملف wav، الرندر مش هيشتغل غير لما حد يكتب الملف بإيده.

    python3 tools/vo_durations.py --vo /path/ep/vo

- بيقرا الـwav بمكتبة `wave` (مفيش ffprobe، مش مضمون في الـrunners الخفيفة).
- لو الملف مش PCM (mp3 جوه wav مثلًا) بيرجع لـffprobe لو موجود.
- بيعلّم السطور المريبة: أقل من ٠.٤ ثانية (سطر فشل) أو أكبر من ٢٠ ثانية (سطر اتكرر).
- بيرجع 2 لو فيه ملف مش مقروء، عشان الخط يوقف بدل ما يكمّل بجدول ناقص.
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import handoff  # noqa: E402


def line_of(name):
    stem = os.path.splitext(os.path.basename(name))[0]
    nums = re.findall(r'\d+', stem)
    return int(nums[-1]) if nums else None


def wav_seconds(path):
    try:
        with wave.open(path) as w:
            sr = w.getframerate()
            return w.getnframes() / float(sr) if sr else None
    except Exception:
        pass
    try:
        out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                              '-of', 'csv=p=0', path], capture_output=True, text=True, timeout=30)
        return float(out.stdout.strip()) if out.returncode == 0 else None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--vo', required=True, help='مجلد فيه ملفات wav')
    ap.add_argument('--out', default=None, help='افتراضي: <vo>/durations.csv')
    ap.add_argument('--short', type=float, default=0.4, help='أقل من كده = سطر فاشل')
    ap.add_argument('--long', type=float, default=20.0, help='أكبر من كده = سطر مش طبيعي')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    files = [os.path.join(a.vo, f) for f in sorted(os.listdir(a.vo))
             if f.lower().endswith('.wav')]
    if not files:
        print('مفيش wav في %s' % a.vo, file=sys.stderr); sys.exit(2)

    rows, bad, sus = [], [], []
    for f in files:
        n = line_of(f)
        d = wav_seconds(f)
        if n is None or d is None:
            bad.append({'file': os.path.basename(f), 'reason': 'رقم السطر أو المدة مش مقروءة'})
            continue
        rows.append({'line': n, 'dur_s': round(d, 2), 'file': os.path.basename(f)})
        if d < a.short:
            sus.append({'line': n, 'dur_s': round(d, 2), 'why': 'قصير أوي'})
        elif d > a.long:
            sus.append({'line': n, 'dur_s': round(d, 2), 'why': 'طويل أوي'})

    rows.sort(key=lambda r: r['line'])
    dup = [r['line'] for i, r in enumerate(rows[1:], 1) if r['line'] == rows[i - 1]['line']]
    gaps = []
    if rows:
        have = {r['line'] for r in rows}
        gaps = [n for n in range(1, max(have) + 1) if n not in have]

    out = a.out or os.path.join(a.vo, 'durations.csv')
    with open(out, 'w', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['line', 'dur_s'])
        for r in rows:
            w.writerow([r['line'], r['dur_s']])

    total = round(sum(r['dur_s'] for r in rows), 2)
    rep = {'vo': a.vo, 'out': out, 'files': len(files), 'lines': len(rows),
           'total_s': total, 'bad': bad, 'suspect': sus, 'duplicate_lines': dup,
           'missing_lines': gaps}
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print('%d سطر · %ss إجمالي · كتبت %s' % (len(rows), total, out))
        for b in bad:
            print('  مش مقروء: %s (%s)' % (b['file'], b['reason']))
        for s in sus:
            print('  مش طبيعي: سطر %d = %ss (%s)' % (s['line'], s['dur_s'], s['why']))
        if gaps:
            print('  سطور ناقصة:', gaps[:10])
        if dup:
            print('  سطور مكررة:', dup[:10])
    # السطر القصير مكتوب في الوصف بتاعه «سطر فاشل» — وبيتطبع ومابيفشّلش. الرقم
    # اللي بيتطبع ومحدش بيفشّل عليه مقياس، مش بوابة.
    checks = {'every_wav_readable': not bad,
              'every_line_length_normal': not sus,
              'no_duplicate_lines': not dup,
              'no_missing_lines': not gaps}
    handoff.emit_gate('vo', checks, 1.0, artifact=out,
                      reasons=(['ملف مش مقروء: %s' % b['file'] for b in bad[:5]]
                               + ['سطر %d مش طبيعي (%ss)' % (s['line'], s['dur_s'])
                                  for s in sus[:5]]
                               + (['سطور ناقصة: %s' % gaps[:8]] if gaps else [])))
    if bad or sus:
        return 2 if bad else 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
