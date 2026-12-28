"""الصور قبل ما تبقى كروت متحركة: هل فيها بكسل كفاية للزووم؟

الرندر بيعمل زووم ١.٠٥ على الصورة. يعني كل فريم محتاج **1920×1.05 = 2016** بكسل
عرض من المصدر. صورة ١٩٢٠ بتتكبّر ٥٪ — الفرق صغير، بس صورة ١٢٨٠ بتتكبّر ٥٧٪
وده بيبان.

    python3 tools/image_res.py --dir ~/ep97b
    python3 tools/image_res.py --dir ~/ep97b --zoom 1.05 --strict

بيطبع لكل صورة: مقاسها، أقصى زووم آمن، والحكم. `--strict` بيوقف (exit 3) لو
فيه صورة مش كفاية. الافتراضي تقرير بس.

**مابيعدّلش أي صورة.** القرار (تجيب صورة أكبر · تقلّل الزووم · تسيبها) لصاحبه.
"""
import argparse
import glob
import json
import os
import sys

W, H = 1920, 1080


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--zoom', type=float, default=1.05, help='أقصى زووم في الرندر')
    ap.add_argument('--strict', action='store_true')
    ap.add_argument('--out')
    a = ap.parse_args()

    try:
        from PIL import Image
    except ImportError:
        print('PIL مش متاح')
        return 2

    files = []
    for ext in ('*.png', '*.jpg', '*.jpeg', '*.webp'):
        files += glob.glob(os.path.join(a.dir, ext))
    files = sorted(f for f in files if '_c.' not in os.path.basename(f))
    if not files:
        print('مفيش صور في %s' % a.dir)
        return 2

    need = int(round(W * a.zoom))
    rows, bad = [], []
    for f in files:
        try:
            with Image.open(f) as im:
                w, h = im.size
        except Exception as e:
            rows.append({'file': os.path.basename(f), 'error': str(e)})
            bad.append(f)
            continue
        max_zoom = round(w / float(W), 2)
        ok = w >= need
        rows.append({'file': os.path.basename(f), 'size': '%dx%d' % (w, h),
                     'max_zoom': max_zoom, 'ok': ok,
                     'upscale_pct': round(100 * (a.zoom / max_zoom - 1), 1) if max_zoom else None})
        if not ok:
            bad.append(f)

    print('محتاج %d بكسل عرض للزووم %.2f · الصور: %d · مش كفاية: %d'
          % (need, a.zoom, len(rows), len(bad)))
    for r in rows:
        if r.get('error'):
            print('  %-16s خطأ: %s' % (r['file'], r['error'][:60]))
        elif not r['ok']:
            print('  %-16s %-10s أقصى زووم %.2f · هيتكبّر %.1f%%'
                  % (r['file'], r['size'], r['max_zoom'], r['upscale_pct']))
    if not bad:
        print('كل الصور فيها بكسل كفاية')
    else:
        print('التصرف: صورة أكبر · أو زووم أقل (%.2f كفاية للـ%d بكسل)' %
              (min(r.get('max_zoom') or 1 for r in rows if r.get('max_zoom')), need))
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump({'dir': os.path.abspath(a.dir), 'need_width': need,
                       'zoom': a.zoom, 'rows': rows}, f, ensure_ascii=False, indent=1)
    if a.strict and bad:
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
