#!/usr/bin/env python3
"""Sort a library folder into: real product photo / card with blurred photo / graphic.

Why: "clean" is not a useful category. What matters is whether an image can serve as a product shot
in the new pipeline. Cards (headline over a heavily blurred photo) are finished artwork, not source photos.

Heuristic, validated by eye on 120 hand-labelled images from our own library: 119/120 correct.
  graphic  : very few unique colours and almost no high-frequency energy
  product  : mostly white/near-white background with real edge detail
  card     : dark full-bleed background or very low edge detail (a blurred backdrop under text)

Usage: python3 classify_images.py --in DIR [--out report.json]
"""
import argparse, json, os, collections, sys
import cv2, numpy as np

IMG_EXT = {'.jpg', '.jpeg', '.png', '.webp'}


def feats(path):
    im = cv2.imread(path)
    if im is None:
        return None
    h, w = im.shape[:2]
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    lap = float(cv2.Laplacian(cv2.resize(g, (320, max(1, int(320 * h / w)))), cv2.CV_64F).var())
    small = cv2.resize(im, (64, 64), interpolation=cv2.INTER_AREA)
    white = float((small.min(axis=2) > 230).mean())
    dark = float((small.max(axis=2) < 60).mean())
    uniq = int(len(np.unique(small.reshape(-1, 3), axis=0)))
    return {'width': w, 'height': h, 'lap': round(lap, 1), 'white': round(white, 3),
            'dark': round(dark, 3), 'uniq': uniq}


def classify(f):
    if f['uniq'] < 250 and f['lap'] < 50:
        return 'graphic'
    if f['white'] >= 0.30 and f['lap'] > 150:
        return 'product'
    if f['dark'] >= 0.25 or f['lap'] < 250:
        return 'card'
    if f['uniq'] < 1200:
        return 'graphic'
    return 'product'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--out', dest='out', default=None)
    a = ap.parse_args()
    rows = []
    for root, _, names in os.walk(a.inp):
        for n in sorted(names):
            if os.path.splitext(n)[1].lower() in IMG_EXT:
                p = os.path.join(root, n)
                f = feats(p)
                if f:
                    rows.append({'name': n, 'path': p, 'class': classify(f), **f})
    if not rows:
        print('مفيش صور في %s — الأداة ماعدّتش على حاجة' % a.inp)
        return 2
    c = collections.Counter(r['class'] for r in rows)
    summary = {'images': len(rows), 'classes': dict(c)}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if a.out:
        json.dump({'summary': summary, 'files': rows}, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    # sys.exit مهم: من غيره كل return من main() بيترمي، والأداة بتخرج ٠
    # دايمًا — يعني كل قرار جواها مالوش أي أثر على اللي بيناديها.
    sys.exit(main())
