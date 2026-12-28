"""كاميرا ثابتة بتختار مكانها من المحتوى، مش من نص الصورة.

الصورة الأفقية في فريم عمودي: بيفضل شريط راسي واحد بس. القص في النص معناه إن
الشريط اللي بيتختار هو اللي في وسط الصورة — واللي مهم ممكن يكون على جنب.

    python3 tools/smart_crop.py --dir /workspace/imgzips_up --target 1080x1920
    python3 tools/smart_crop.py --dir ~/ep97b --json

**نافذة واحدة ثابتة لكل شوت** — مفيش تتبّع ومفيش حركة. الكاميرا اللي بتجري
بترجّج الإحساس، والمطلوب كادر ذكي ساكن.

الأهمية = خريطة الحدود (أقوى ١٠٪ بكسلات). بنجرّب كل الأشرطة الممكنة بخطوة ١٪
من العرض ونختار اللي بيحوّي أكتر أهمية.
"""
import argparse
import glob
import json
import os
import sys

TOP_PCT = 90      # أقوى ١٠٪ بكسلات = «محتوى مهم»
STEP_PCT = 1      # خطوة البحث كنسبة من العرض


def analyse(path, target=(1080, 1920)):
    from PIL import Image, ImageFilter
    import numpy as np
    with Image.open(path) as im0:
        im = im0.convert('L')
    W, H = im.size
    tw, th = target
    fill = max(tw / float(W), th / float(H))
    win = min(W, int(round((tw / fill))))
    g = np.asarray(im.filter(ImageFilter.FIND_EDGES), dtype=float)
    mask = g >= np.percentile(g, TOP_PCT)
    total = float(mask.sum())
    if total == 0:
        return None
    cols = mask.sum(axis=0)
    csum = np.concatenate([[0.0], np.cumsum(cols)])
    best, best_x = -1.0, 0
    step = max(1, int(W * STEP_PCT / 100))
    for x in range(0, max(1, W - win) + 1, step):
        got = csum[x + win] - csum[x]
        if got > best:
            best, best_x = got, x
    center_x = (W - win) // 2
    center = csum[center_x + win] - csum[center_x]
    return {'file': os.path.basename(path), 'size': '%dx%d' % (W, H),
            'window_px': win, 'window_pct': round(100.0 * win / W, 1),
            'center_pct': round(100.0 * center / total, 1),
            'best_pct': round(100.0 * best / total, 1),
            'best_x_pct': round(100.0 * best_x / W, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--target', default='1080x1920')
    ap.add_argument('--strict', action='store_true',
                    help='يوقف (3) لو أحسن كادر بيحوّي أقل من --min')
    ap.add_argument('--min', type=float, default=60.0)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    tw, th = (int(x) for x in a.target.lower().split('x'))
    files = []
    for ext in ('*.png', '*.jpg', '*.jpeg', '*.webp'):
        files += glob.glob(os.path.join(a.dir, ext))
    files = sorted(f for f in files if '_c.' not in os.path.basename(f))
    rows = [r for r in (analyse(f, (tw, th)) for f in files) if r]
    if not rows:
        print('مفيش صور')
        return 2
    c = sum(r['center_pct'] for r in rows) / len(rows)
    b = sum(r['best_pct'] for r in rows) / len(rows)
    if a.json:
        print(json.dumps({'target': a.target, 'images': len(rows),
                          'center_avg_pct': round(c, 1), 'best_avg_pct': round(b, 1),
                          'rows': rows}, ensure_ascii=False, indent=1))
    else:
        print('صور: %d · الفريم %s · الشريط %.0f%% من العرض'
              % (len(rows), a.target, rows[0]['window_pct']))
        print('  القص في النص:    بيحوّي %.0f%% من المحتوى المهم' % c)
        print('  الكادر الذكي:    بيحوّي %.0f%% من المحتوى المهم' % b)
        for r in rows[:5]:
            print('   %-16s %-11s نص %.0f%% · ذكي %.0f%% (عند %.0f%% من العرض)'
                  % (r['file'], r['size'], r['center_pct'], r['best_pct'], r['best_x_pct']))
    if a.strict and b < a.min:
        print('STOP: أحسن كادر %.0f%% أقل من %.0f%%' % (b, a.min))
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
