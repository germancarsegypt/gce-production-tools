"""مستوى كل سطر صوت في الحلقة — قبل الرندر، مش بعد ما الفيديو يطلع.

الفحص الحالي بيقيس الملف النهائي كوحدة واحدة. المشكلة اللي مابيشوفهاش: سطر واحد
أعلى أو أوطى من باقي الحلقة. الفيديو كله بيطلع -14 LUFS، ووسطه سطر بيرتفع فجأة.

    python3 tools/vo_levels.py --pack ~/episodes/ep97
    python3 tools/vo_levels.py --pack ~/episodes/ep97 --strict --tol 1.5

بيطبع: كل سطر ومستواه، الوسيط، واللي برّه السماحية.
الافتراضي **تقرير بس** (exit 0). `--strict` بيخلي الفرق الكبير يوقف (exit 3).
مفيش أي تعديل على الملفات — قياس بس.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

I_RE = re.compile(r'I:\s+(-?\d+\.?\d*) LUFS')


def lufs(path):
    r = subprocess.run(['ffmpeg', '-nostats', '-i', path, '-af', 'ebur128', '-f', 'null', '-'],
                       capture_output=True, text=True)
    vals = I_RE.findall(r.stderr or '')
    return float(vals[-1]) if vals else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pack', required=True)
    ap.add_argument('--tol', type=float, default=1.5, help='السماحية حول الوسيط بالديسبل')
    ap.add_argument('--report-only', action='store_true',
                    help='قياس بس من غير ما يفشّل (الافتراضي بوابة)')
    ap.add_argument('--out')
    a = ap.parse_args()

    vo = os.path.join(a.pack, 'vo')
    files = sorted(glob.glob(os.path.join(vo, '*.wav')))
    if not files:
        print('مفيش wav في %s' % vo)
        return 2

    rows = []
    for f in files:
        rows.append({'line': os.path.basename(f), 'lufs': lufs(f)})
    got = [r['lufs'] for r in rows if r['lufs'] is not None]
    if not got:
        print('مفيش قياس — ffmpeg مردّش أرقام')
        return 2
    got.sort()
    n = len(got)
    med = got[n // 2] if n % 2 else (got[n // 2 - 1] + got[n // 2]) / 2
    for r in rows:
        r['delta'] = round(r['lufs'] - med, 1) if r['lufs'] is not None else None
        r['out'] = (r['delta'] is not None and abs(r['delta']) > a.tol)

    outliers = [r for r in rows if r['out']]
    spread = round(max(got) - min(got), 1)
    print('الوسيط %.1f LUFS · الفرق بين أعلى وأوطى سطر %.1f dB · السماحية ±%.1f'
          % (med, spread, a.tol))
    for r in rows:
        if r['out']:
            print('  %-18s %6.1f LUFS  (%+.1f dB)' % (r['line'], r['lufs'], r['delta']))
    if not outliers:
        print('كل السطور داخل السماحية')
    rec = {'pack': os.path.abspath(a.pack), 'lines': len(rows), 'median': med,
           'spread_db': spread, 'tol': a.tol, 'outliers': [r['line'] for r in outliers],
           'rows': rows}
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(rec, f, ensure_ascii=False, indent=1)
    if not a.report_only and outliers:
        print('STOP: %d سطر برّه السماحية' % len(outliers))
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
