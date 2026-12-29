#!/usr/bin/env python3
"""Read Arabic captions back off a rendered video and prove they are the words we meant.

Why this exists: a caption can render as tofu boxes, as disconnected letters, or in reversed
word order, and the file still plays fine. Only reading the pixels back catches that.

Tesseract cannot read a 1080x1920 frame directly - the caption is a few hundred pixels wide and
the product photo next to it confuses the layout analyser. So this tool crops the caption band,
enlarges it, and tries several binarisations, then keeps the best match for each expected line.

Usage:
  python3 caption_check.py --video card.mp4 --expect "فلتر الهوا المسدود"
  python3 caption_check.py --video v.mp4 --expect "..." --at 1.5,3.5,5.5
  python3 caption_check.py --image frame.png --expect "..." [--band 0.55,0.90]

  --band   vertical slice of the frame to read, as a fraction of height (default 0.50,0.95)
  --min    similarity below this is a miss (default 0.60)
  --scale  enlargement factor before OCR (default 3)

Exit code 0 when every expected line is found, 2 when any is missing.
"""
import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import handoff  # noqa: E402

TESSDATA = os.environ.get('TESSDATA_PREFIX', '/workspace/tessdata')
TASHKEEL = re.compile(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]')


def norm_ar(s):
    """Fold Arabic to a comparison form: no diacritics, unified alef/ya/ta-marbuta, single spaces."""
    s = TASHKEEL.sub('', s)
    s = re.sub(r'[أإآٱ]', 'ا', s)
    s = s.replace('ى', 'ي').replace('ة', 'ه')
    s = re.sub(r'[^\w\u0600-\u06ff]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip().lower()


def ocr(path, psm, lang='ara'):
    env = dict(os.environ, TESSDATA_PREFIX=TESSDATA)
    p = subprocess.run(['tesseract', path, '-', '-l', lang, '--psm', str(psm)],
                       capture_output=True, text=True, env=env, timeout=120)
    return p.stdout


def variants(crop, scale):
    """Three ways of showing the same caption to tesseract; captions differ in how they are drawn."""
    out = []
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    big = cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    out.append(('gray', big))
    _, otsu = cv2.threshold(big, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    out.append(('otsu', otsu))
    # captions are often light letters with a dark stroke: take the stroke, fill the holes,
    # invert, and the letters come back solid and readable whatever colour they were.
    dark = (big < 90).astype(np.uint8) * 255
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    cnts, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    solid = np.zeros_like(dark)
    for c in cnts:
        if cv2.contourArea(c) > 40 * scale * scale / 9:
            cv2.drawContours(solid, [c], -1, 255, -1)
    out.append(('stroke', 255 - solid))
    return out


def read_frame(path, band, scale, tmp, tag):
    im = cv2.imread(path)
    if im is None:
        return []
    h = im.shape[0]
    y0, y1 = int(h * band[0]), int(h * band[1])
    crop = im[y0:y1, :]
    lines = []
    for name, img in variants(crop, scale):
        p = os.path.join(tmp, f'{tag}_{name}.png')
        cv2.imwrite(p, img)
        for psm in (6, 11):
            lines.extend(ocr(p, psm).splitlines())
    return [ln for ln in lines if ln.strip()]


def score(expected, lines):
    e = norm_ar(expected)
    best, best_line = 0.0, ''
    for ln in lines:
        n = norm_ar(ln)
        if not n:
            continue
        r = difflib.SequenceMatcher(None, e, n).ratio()
        if e and e in n:
            r = max(r, 0.95)
        if r > best:
            best, best_line = r, ln.strip()
    return round(best, 3), best_line


def frame_times(video, at):
    if at:
        return [float(x) for x in at.split(',')]
    d = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                        '-of', 'csv=p=0', video], capture_output=True, text=True).stdout.strip()
    dur = float(d or 1)
    # three points across the middle of the clip, where a caption is most likely to be up
    return [round(dur * f, 2) for f in (0.35, 0.55, 0.75)]


def run_manifest(a):
    """Check a whole batch. One row per caption line, so a card with two lines appears twice."""
    jobs = {}
    order = []
    for line in open(a.manifest, encoding='utf-8'):
        line = line.rstrip('\n')
        if not line or line.startswith('#'):
            continue
        video, _, expect = line.partition('\t')
        if video not in jobs:
            jobs[video] = []
            order.append(video)
        if expect.strip():
            jobs[video].append(expect.strip())
    out = {'videos': len(order), 'failed': [], 'results': []}
    for v in order:
        args = ['--video', v, '--band', a.band, '--min', str(a.min), '--scale', str(a.scale)]
        if a.at:
            args += ['--at', a.at]
        for e in jobs[v]:
            args += ['--expect', e]
        p = subprocess.run([sys.executable, __file__] + args, capture_output=True, text=True)
        try:
            d = json.loads(p.stdout)
        except Exception:
            out['failed'].append({'video': v, 'error': p.stderr.strip()[:200]})
            continue
        row = {'video': v, 'pass': d.get('pass'),
               'scores': [(r['score'], r['pass']) for r in d.get('results', [])]}
        out['results'].append(row)
        if not d.get('pass'):
            out['failed'].append({'video': v, 'results': d.get('results')})
    out['passed'] = out['videos'] - len(out['failed'])
    print(json.dumps(out, ensure_ascii=False, indent=1))
    handoff.emit_gate('label', {'captions_on_screen': not out['failed']}, 1.0,
                      artifact=a.manifest,
                      reasons=['فيديو %s: الكابشن مش موجود' % f.get('video')
                               for f in out['failed'][:10]])
    sys.exit(0 if not out['failed'] else 3)   # ٣ = رفض · ٢ = مفيش مدخل


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--video')
    ap.add_argument('--manifest', help='TSV: video<TAB>expected caption line (video may repeat)')
    ap.add_argument('--image')
    ap.add_argument('--expect', action='append', default=[])
    ap.add_argument('--at', default=None)
    ap.add_argument('--band', default='0.50,0.95')
    ap.add_argument('--min', type=float, default=0.60)
    ap.add_argument('--scale', type=int, default=3)
    a = ap.parse_args()
    if a.manifest:
        return run_manifest(a)
    if not a.video and not a.image:
        print('need --video, --image or --manifest', file=sys.stderr); sys.exit(2)
    band = tuple(float(x) for x in a.band.split(','))
    tmp = tempfile.mkdtemp()

    frames = []
    if a.image:
        frames = [a.image]
    else:
        for i, t in enumerate(frame_times(a.video, a.at)):
            o = os.path.join(tmp, f'f{i}.png')
            subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(t), '-i', a.video,
                            '-frames:v', '1', '-y', o], capture_output=True)
            if os.path.exists(o):
                frames.append(o)

    all_lines = []
    for i, f in enumerate(frames):
        all_lines.extend(read_frame(f, band, a.scale, tmp, f'v{i}'))

    res = {'frames': len(frames), 'results': []}
    ok = True
    for exp in a.expect:
        s, line = score(exp, all_lines)
        passed = s >= a.min
        ok = ok and passed
        res['results'].append({'expected': exp, 'score': s, 'best_ocr_line': line, 'pass': passed})
    res['pass'] = ok if a.expect else None
    if not a.expect:
        res['ocr_sample'] = [ln for ln in all_lines[:20]]
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if not a.expect:
        # مفيش سطر متوقع = مفيش مقارنة. الفحص ده ما اشتغلش، ومش "عدّى".
        handoff.emit_gate('label', {'caption_expectation_given': False}, 0.0,
                          artifact=a.video or a.image or '', status='blocked',
                          reasons=['مفيش --expect — مفيش حاجة تتقارن بالكابشن'])
    else:
        handoff.emit_gate('label', {'captions_on_screen': ok}, 1.0,
                          artifact=a.video or a.image or '',
                          reasons=['كابشن مش موجود: %s' % r['expected']
                                   for r in res['results'] if not r['pass']][:10])
    sys.exit(0 if ok else 2)


if __name__ == '__main__':
    # sys.exit: لو main رجّعت كود، من غيره بيترمي والأداة بتخرج ٠ دايمًا
    sys.exit(main())
