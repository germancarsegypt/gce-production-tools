#!/usr/bin/env python3
"""Flag library images that carry a product-brand watermark or logo text.

Why: images with a brand mark (MAHLE, LEMFOERDER, MS Service, DRO, PanTec ...) cannot be used on a
monetised channel. This runs OCR over every image and reports which brand words appear, so a human
reviews a short list instead of 202 images.

Limits, stated plainly: OCR reads printed brand text, not graphic logos. A stylised logo with no
legible text will not be caught. Treat the output as a candidate list, not a clearance certificate.

Usage:
  python3 watermark_scan.py --in DIR [--out report.json] [--workers 8] [--brands extra1,extra2]
"""
import argparse, json, os, re, subprocess, sys
from concurrent.futures import ProcessPoolExecutor, as_completed

IMG_EXT = {'.jpg', '.jpeg', '.png', '.webp'}
TESSDATA = os.environ.get('TESSDATA_PREFIX', '/workspace/tessdata')

BRANDS = [
    'mahle', 'lemforder', 'lemfoerder', 'ms service', 'dro', 'pantec', 'febi', 'mannol',
    'liqui moly', 'liquimoly', 'shell', 'swag', 'blue print', 'blueprint', 'mann', 'hengst',
    'bosch', 'textar', 'sachs', 'zf', 'contitech', 'hepu', 'varta', 'autodoc', 'bilstein',
    'brembo', 'denso', 'ngk', 'valeo', 'ina', 'skf', 'gates', 'motul', 'castrol', 'total',
    'arnott', 'sachs', 'knecht', 'purflux', 'meyle', 'trw', 'ate', 'pagid', 'bosal',
    # added 2026-12-23 from the production agent's rejected list
    'bam', 'mahle', 'dro', 'ms service', 'pantec', 'beru', 'lemforder', 'lemfoerder',
    '3 year', 'no image', 'made in germany',
]


def norm(s):
    s = s.lower()
    s = s.replace('ö', 'o').replace('ä', 'a').replace('ü', 'u').replace('ß', 'ss')
    return re.sub(r'[^a-z0-9 ]+', ' ', s)


def ocr(path):
    """بيرجّع (النص، اتقرا ولا لأ).

    قبل كده كان `except: pass` — يعني لو tesseract مش متسطّب، كل صورة تطلع نص
    فاضي، وكل صورة تطلع «نضيفة». فحص بيقول «مفيش علامة مائية» وهو ماشافش حاجة.
    """
    env = dict(os.environ, TESSDATA_PREFIX=TESSDATA)
    out, ran = [], False
    for lang in ('eng', 'ara'):
        try:
            p = subprocess.run(['tesseract', path, '-', '-l', lang],
                               capture_output=True, text=True, env=env, timeout=120)
            if p.returncode == 0:
                ran = True
                out.append(p.stdout)
        except Exception:
            continue
    return '\n'.join(out), ran


def scan_one(args):
    path, brands = args
    text, ran = ocr(path)
    n = norm(text)
    tokens = set(n.split())
    hits = set()
    for b in brands:
        if not b:
            continue
        if ' ' in b:
            if b in n:
                hits.add(b)
        elif len(b) <= 4:
            # short marks ("ate", "dro", "zf") only count as a whole word, otherwise they match
            # ordinary words like "water" or "plate"
            if b in tokens:
                hits.add(b)
        elif b in tokens or b in n:
            hits.add(b)
    hits = sorted(hits)
    return {'file': path, 'name': os.path.basename(path), 'brands': hits,
            'flagged': bool(hits), 'chars': len(text.strip()),
            'readable': bool(ran and text.strip())}


def collect(inp):
    out = []
    for root, _, names in os.walk(inp):
        for n in names:
            if os.path.splitext(n)[1].lower() in IMG_EXT:
                out.append(os.path.join(root, n))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--out', dest='out', default=None)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--brands', default=None, help='extra brand words, comma separated')
    a = ap.parse_args()
    brands = list(BRANDS)
    if a.brands:
        brands += [b.strip().lower() for b in a.brands.split(',') if b.strip()]
    files = collect(a.inp)
    print(f'{len(files)} images')
    if not files:
        print('مفيش صور في %s — الفحص ماعدّاش على حاجة' % a.inp)
        return 2
    res = []
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(scan_one, (f, brands)): f for f in files}
        for i, fu in enumerate(as_completed(futs), 1):
            r = fu.result(); res.append(r)
            if r['flagged']:
                print(f"  FLAG {r['name']}: {', '.join(r['brands'])}", flush=True)
    flagged = [r for r in res if r['flagged']]
    # صورة الفحص ماقدرش يقراها مش صورة نضيفة. الفحص مش بوابة كشف (مسك ١ من ٣
    # بعينها)، بس «مقدرتش أقرا» لازم توقف — دي مش مسألة دقة، دي مسألة إن الفحص
    # ماحصلش.
    unread = [r for r in res if not r['readable']]
    summary = {'images': len(res), 'flagged': len(flagged),
               'clean': len(res) - len(flagged) - len(unread),
               'unreadable': len(unread),
               'brands_seen': sorted({b for r in flagged for b in r['brands']})}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if unread:
        print('  مقروءش %d صورة (tesseract ناقص أو الصورة مفيهاش نص مقروء): %s'
              % (len(unread), ', '.join(r['name'] for r in unread[:5])))
        if a.out:
            json.dump({'summary': summary, 'files': res}, open(a.out, 'w', encoding='utf-8'),
                      ensure_ascii=False, indent=1)
        return 3
    if a.out:
        json.dump({'summary': summary, 'files': res}, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
