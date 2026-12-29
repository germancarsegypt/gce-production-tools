#!/usr/bin/env python3
"""Publish-gate freeze check, using the gate's own command, verbatim:

    ffmpeg -i <file> -vf freezedetect=n=0.0005:d=1.5 -map 0:v -f null -

Any frozen run of >= 1.5 s is a FAIL. Reports each segment with start/duration/end.

Usage: python3 gate_freeze.py <file|dir> [--json out.json] [--workers N]
"""
import argparse, json, os, re, subprocess, statistics, sys
from concurrent.futures import ProcessPoolExecutor, as_completed

VIDEO_EXT = {'.mp4', '.mov', '.mkv', '.m4v'}
GATE_VF = 'freezedetect=n=0.0005:d=1.5'
MIN_RUN = 1.5


def gate(path):
    cmd = ['ffmpeg', '-i', path, '-vf', GATE_VF, '-map', '0:v', '-f', 'null', '-']
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    err = p.stderr
    starts = [float(m) for m in re.findall(r'freeze_start:\s*(-?\d+(?:\.\d+)?)', err)]
    durs = [float(m) for m in re.findall(r'freeze_duration:\s*(-?\d+(?:\.\d+)?)', err)]
    ends = [float(m) for m in re.findall(r'freeze_end:\s*(-?\d+(?:\.\d+)?)', err)]
    dur = None
    m = re.search(r'Duration:\s*(\d+):(\d+):(\d+\.\d+)', err)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    segs = []
    for i, s in enumerate(starts):
        d = durs[i] if i < len(durs) else None
        e = ends[i] if i < len(ends) else None
        if d is None and e is not None:
            d = e - s
        if d is None:
            # segment still open at EOF: runs to the end of the file
            if dur is not None:
                d = max(dur - s, 0.0)
            else:
                continue
        segs.append({'start': round(s, 2), 'duration': round(d, 2), 'end': round(e, 2) if e else round(s + d, 2)})
    fails = [s for s in segs if s['duration'] >= MIN_RUN]
    return {
        'file': path, 'name': os.path.basename(path), 'duration': round(dur, 2) if dur else None,
        'segments': segs, 'frozen_segments': len(fails),
        'longest': max([s['duration'] for s in segs], default=0.0),
        'frozen_seconds': round(sum(s['duration'] for s in fails), 2),
        'pass': len(fails) == 0,
        'error': p.stderr.strip()[:200] if p.returncode != 0 else None,
    }


def collect(inp):
    if os.path.isfile(inp):
        return [inp]
    out = []
    for root, _, names in os.walk(inp):
        for n in names:
            if os.path.splitext(n)[1].lower() in VIDEO_EXT:
                out.append(os.path.join(root, n))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inp')
    ap.add_argument('--json', dest='out', default=None)
    ap.add_argument('--workers', type=int, default=4)
    a = ap.parse_args()
    files = collect(a.inp)

    if not files:
        print("مفيش ملفات في %s — الأداة ماعدّتش على حاجة" % a.inp)
        return 2
    print(f'{len(files)} files')
    res = []
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(gate, f): f for f in files}
        for i, fu in enumerate(as_completed(futs), 1):
            r = fu.result(); res.append(r)
            seg = '; '.join(f"{s['start']}s({s['duration']}s)" for s in r['segments'])
            print(f"[{i}/{len(files)}] {r['name']}: {'PASS' if r['pass'] else 'FAIL'} frozen={r['frozen_segments']} longest={r['longest']}s  {seg}")
    ok = sum(1 for r in res if r['pass'])
    print(json.dumps({'files': len(res), 'pass': ok, 'fail': len(res) - ok}, ensure_ascii=False))
    if a.out:
        json.dump(res, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    # sys.exit مهم: من غيره كل return من main() بيترمي، والأداة بتخرج ٠
    # دايمًا — يعني كل قرار جواها مالوش أي أثر على اللي بيناديها.
    sys.exit(main())
