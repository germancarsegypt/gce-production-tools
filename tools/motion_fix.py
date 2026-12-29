#!/usr/bin/env python3
"""Frozen-video DIAGNOSTIC only. It measures and reports; it never alters a file.

Judged with the publish gate's own command (via gate_freeze.py):
    ffmpeg -i <file> -vf freezedetect=n=0.0005:d=1.5 -map 0:v -f null -

Verdicts:
  pass        no frozen run at the gate's threshold
  borderline  longest frozen run 1.5 s .. 4 s   (likely a threshold problem, not a dead video)
  dead        longest frozen run >= 4 s          (a real still image held for seconds)

The motion-adding code that used to live here (light band, dot, grain) was removed on 2026-12-23:
it existed only to satisfy the checker and changed the picture the viewer sees.
Do not reintroduce it. If a file is `dead`, the answer is to rebuild the shot, not to decorate it.

Usage:
  python3 motion_fix.py detect --in DIR [--out report.json] [--workers 8]
"""
import argparse, json, os, sys, statistics
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_freeze import gate, collect

BORDERLINE_S = 1.5
DEAD_S = 4.0


def classify(path):
    r = gate(path)
    longest = r['longest'] or 0.0
    if r['pass']:
        v = 'pass'
    elif longest >= DEAD_S:
        v = 'dead'
    else:
        v = 'borderline'
    r['verdict'] = v
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['detect'])
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--out', dest='out', default=None)
    ap.add_argument('--workers', type=int, default=8)
    a = ap.parse_args()
    files = collect(a.inp)

    if not files:
        print("مفيش ملفات في %s — الأداة ماعدّتش على حاجة" % a.inp)
        return 2
    print(f'{len(files)} files')
    res = []
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(classify, f): f for f in files}
        for i, fu in enumerate(as_completed(futs), 1):
            r = fu.result(); res.append(r)
            seg = '; '.join(f"{s['start']}s({s['duration']}s)" for s in r['segments'][:6])
            print(f"[{i}/{len(files)}] {r['name']}: {r['verdict'].upper()} longest={r['longest']}s segs={r['frozen_segments']} {seg}")
    counts = {}
    for r in res:
        counts[r['verdict']] = counts.get(r['verdict'], 0) + 1
    summary = {'files': len(res), 'verdicts': counts,
               'dead_files': [r['name'] for r in res if r['verdict'] == 'dead'],
               'borderline_files': [r['name'] for r in res if r['verdict'] == 'borderline']}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if a.out:
        json.dump({'summary': summary, 'files': res}, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    # sys.exit مهم: من غيره كل return من main() بيترمي، والأداة بتخرج ٠
    # دايمًا — يعني كل قرار جواها مالوش أي أثر على اللي بيناديها.
    sys.exit(main())
