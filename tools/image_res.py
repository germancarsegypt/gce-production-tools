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
    ap.add_argument('--target', default='1920x1080',
                    help='مقاس الفريم: 1920x1080 للطويل · 1080x1920 للشورت')
    ap.add_argument('--report-only', action='store_true',
                    help='قياس بس من غير ما يفشّل (الافتراضي بوابة)')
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

    tw, th = (int(x) for x in a.target.lower().split('x'))
    need = int(round(tw * a.zoom))
    rows, bad = [], []
    for f in files:
        try:
            with Image.open(f) as im:
                w, h = im.size
        except Exception as e:
            rows.append({'file': os.path.basename(f), 'error': str(e)})
            bad.append(f)
            continue
        max_zoom = round(w / float(tw), 2)
        # التكبير الحقيقي: بنملأ الفريم من غير تشويه، والتكبير بييجي من الضلع الأصغر
        fill = max(tw / float(w), th / float(h))
        keep_w = min(1.0, (tw / fill) / w)   # نسبة العرض اللي بتفضل بعد القص
        ok = w >= need
        rows.append({'file': os.path.basename(f), 'size': '%dx%d' % (w, h),
                     'max_zoom': max_zoom, 'ok': ok,
                     'fill_scale': round(fill, 2),
                     'keep_width_pct': round(100 * keep_w, 0),
                     'upscale_pct': round(100 * (a.zoom / max_zoom - 1), 1) if max_zoom else None})
        if not ok:
            bad.append(f)

    print('محتاج %d بكسل عرض للزووم %.2f · الصور: %d · مش كفاية: %d'
          % (need, a.zoom, len(rows), len(bad)))
    for r in rows:
        if r.get('error'):
            print('  %-16s خطأ: %s' % (r['file'], r['error'][:60]))
        elif not r['ok']:
            print('  %-16s %-10s أقصى زووم %.2f · هيتكبّر %.1f%% · بيفضل %.0f%% من العرض'
                  % (r['file'], r['size'], r['max_zoom'], r['upscale_pct'],
                     r['keep_width_pct']))
    if not bad:
        print('كل الصور فيها بكسل كفاية')
    else:
        print('التصرف: صورة أكبر · أو زووم أقل (%.2f كفاية للـ%d بكسل)' %
              (min(r.get('max_zoom') or 1 for r in rows if r.get('max_zoom')), need))
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump({'dir': os.path.abspath(a.dir), 'need_width': need,
                       'zoom': a.zoom, 'rows': rows}, f, ensure_ascii=False, indent=1)
    # بوابة افتراضيًا: رقم بيتطبع ومحدش بيفشّل عليه = مقياس، مش بوابة. نفس قرار
    # `--vo` في wer (بقى بوابة ٠٫٨). `--report-only` للقياس وقت الاستكشاف.
    if bad and not a.report_only:
        print('بوابة: %d صورة مش كفاية للزووم %.2f' % (len(bad), a.zoom))
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
