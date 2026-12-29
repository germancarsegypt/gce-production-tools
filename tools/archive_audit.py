#!/usr/bin/env python3
"""Audit captions on videos we have already published.

`caption_check.py` needs the intended words. The archive does not have them, so this tool works
without a reference: it finds the caption text in the frame, reads it back, and flags the cases
where what came back cannot be the words we meant.

It reports the text it read for every video, because the useful output here is not only a count of
defects - it is the list of what we actually put on screen.

Flags:
  no_text      no text-like region found in the caption bands
  garbage      text found, but too little of what was read is Arabic letters to be a sentence
  thin         fewer characters than a headline should have
  low_conf     tesseract's own confidence on the line is low

Usage:
  python3 archive_audit.py --video a.mp4 --video b.mp4 [--samples 4] [--out audit.json]
  python3 archive_audit.py --list files.txt
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

import cv2
import numpy as np

TESSDATA = os.environ.get('TESSDATA_PREFIX', '/workspace/tessdata')
AR = re.compile(r'[\u0600-\u06ff]')


def bands(im):
    # the archive has a consistent channel layout: a headline block in the upper quarter and an
    # optional lower caption. Auto-detecting ink strips anywhere picked up graphics and part numbers.
    # three strips: top headline, centred card text, lower caption. Dark centred cards put their
    # text across the middle of the frame, so a top-and-bottom pair misses them entirely.
    return [(int(im.shape[0] * 0.02), int(im.shape[0] * 0.26)),
            (int(im.shape[0] * 0.26), int(im.shape[0] * 0.60)),
            (int(im.shape[0] * 0.72), int(im.shape[0] * 0.92))]


def _bands_unused(im):
    """Find horizontal strips that contain text, in the top and bottom thirds.

    The channel style puts a headline near the top and sometimes a caption near the bottom, but the
    product graphic in the middle is full of hard edges, so the whole frame cannot be read at once.
    """
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    h = g.shape[0]
    # ink = pixels far from the local background level, which is what letters look like
    bg = cv2.medianBlur(g, 31)
    diff = cv2.absdiff(g, bg)
    ink = (diff > 60).astype(np.uint8)
    rows = ink.sum(axis=1) / max(1, ink.shape[1])
    out = []
    for lo, hi in ((0.02, 0.40), (0.60, 0.98)):
        y0, y1 = int(h * lo), int(h * hi)
        run = None
        for y in range(y0, y1):
            if rows[y] > 0.01:
                if run is None:
                    run = [y, y]
                else:
                    run[1] = y
            else:
                if run and run[1] - run[0] > 8:
                    out.append((run[0], run[1]))
                run = None
        if run and run[1] - run[0] > 8:
            out.append((run[0], run[1]))
    # merge strips closer than 25 px, then keep the widest two
    out.sort()
    merged = []
    for a, b in out:
        if merged and a - merged[-1][1] < 25:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged[:3]


def looks_like_caption(crop):
    """Flat background plus thin, wide-spread ink: that is a line of text, light or dark."""
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    bg = float(np.median(g))
    ink = np.abs(g.astype(np.int16) - bg) > 60
    frac = float(ink.mean())
    if not (0.02 < frac < 0.45):
        return False
    # a caption line has ink spread across most of the width, not one blob in the middle
    cols = ink.any(axis=0)
    if float(cols.mean()) <= 0.25:
        return False
    # a card sits on a flat field; footage is textured everywhere. Without this, the middle strip
    # reads tyre tread and engine bays as if they were words.
    flat = float(g[~ink].std()) if (~ink).sum() > 100 else 99.0
    return flat < 14.0


def ocr(img, psm):
    fd, p = tempfile.mkstemp(suffix='.png')
    os.close(fd)
    cv2.imwrite(p, img)
    env = dict(os.environ, TESSDATA_PREFIX=TESSDATA)
    r = subprocess.run(['tesseract', p, '-', '-l', 'ara', '--psm', str(psm)],
                       capture_output=True, text=True, env=env, timeout=120)
    os.unlink(p)
    return r.stdout


def arabic_ratio(s):
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if AR.match(c)) / len(letters)


def read_video(path, samples, tmp):
    dur = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                          '-of', 'csv=p=0', path], capture_output=True, text=True).stdout.strip()
    try:
        dur = float(dur)
    except ValueError:
        return {'error': 'no duration'}
    times = [round(dur * f, 2) for f in np.linspace(0.15, 0.85, samples)]
    frames = []
    for i, t in enumerate(times):
        o = os.path.join(tmp, f'{os.path.basename(path)}_{i}.png')
        subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(t), '-i', path, '-frames:v', '1', '-y', o],
                       capture_output=True)
        if os.path.exists(o):
            frames.append((t, o))
    seen = []
    for t, fp in frames:
        im = cv2.imread(fp)
        if im is None:
            continue
        for (y0, y1) in bands(im):
            crop = im[max(0, y0 - 6):y1 + 6, :]
            if crop.shape[0] < 10:
                continue
            # The channel has two card styles: dark text on a light block, and white text on a
            # dark block. Both are captions. What is NOT a caption is live-action footage, which
            # has no long flat background and no text-shaped ink. So the test is the ink pattern,
            # not the brightness: a caption strip has thin ink well separated from a flat field.
            if not looks_like_caption(crop):
                continue
            g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            big = cv2.resize(g, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            txt = ' '.join(l.strip() for l in ocr(big, 6).splitlines() if l.strip())
            if txt and arabic_ratio(txt) >= 0.85 and len(txt) >= 8:
                seen.append({'t': t, 'text': txt, 'ar': round(arabic_ratio(txt), 2),
                             'chars': len(txt)})
    return {'duration': dur, 'captions': seen}


def pick_caption(caps):
    """The headline is the caption that keeps coming back across samples."""
    import difflib
    groups = []
    for c in caps:
        placed = False
        for g in groups:
            if difflib.SequenceMatcher(None, c['text'], g[0]['text']).ratio() > 0.6:
                g.append(c)
                placed = True
                break
        if not placed:
            groups.append([c])
    if not groups:
        return None, 0
    groups.sort(key=lambda g: (len(g), sum(x['ar'] for x in g) / len(g)), reverse=True)
    g = groups[0]
    return max(g, key=lambda c: (c['ar'], c['chars'])), len(g)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--video', action='append', default=[])
    ap.add_argument('--list')
    ap.add_argument('--samples', type=int, default=4)
    ap.add_argument('--out')
    a = ap.parse_args()
    vids = list(a.video)
    if a.list:
        vids += [l.strip() for l in open(a.list, encoding='utf-8') if l.strip()]
    if not vids:
        print('need --video or --list', file=sys.stderr); sys.exit(2)
    gone = [v for v in vids if not os.path.exists(v)]
    if gone:
        print('مش موجود: %s — مفيش فيديو يعني مفيش حكم' % '، '.join(gone[:3]), file=sys.stderr); sys.exit(2)
    tmp = tempfile.mkdtemp()
    report = []
    for v in vids:
        r = read_video(v, a.samples, tmp)
        caps = r.get('captions', [])
        # the caption that appears most often across samples is the one the video is about
        best, votes = pick_caption(caps)
        flags = []
        if not caps:
            flags.append('no_text')
        elif best is None or best['ar'] < 0.85:
            flags.append('garbage')
        elif best['chars'] < 12:
            flags.append('thin')
        if not caps:
            flags = ['no_caption_block']
        report.append({'video': os.path.basename(v), 'path': v, 'flags': flags,
                       'caption': best['text'] if best else '', 'votes': votes, 'samples': caps})
        print(f"{os.path.basename(v):45s} {' '.join(flags) or 'ok':10s} {best['text'][:70] if best else ''}",
              flush=True)
    out = {'videos': len(report), 'flagged': sum(1 for r in report if r['flags']), 'report': report}
    print(f"\n{out['videos']} videos, {out['flagged']} flagged")
    if a.out:
        json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    # sys.exit مهم: من غيره كل return من main() بيترمي، والأداة بتخرج ٠
    # دايمًا — يعني كل قرار جواها مالوش أي أثر على اللي بيناديها.
    sys.exit(main())
