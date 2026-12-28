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


def choose(path, target=(1920, 1080), top=TOP_PCT, step_pct=STEP_PCT):
    """بيرجّع النافذة اللي فيها أكبر قدر من المحتوى المهم.

    المحور اللي بيتقص بس هو اللي بيتحرك فيه البحث: صورة أفقية في فريم عمودي
    بتتقص عرضياً، وصورة مربعة في فريم أفقي بتتقص طولياً. الاتنين بيتعالجوا بنفس
    الطريقة — نافذة واحدة ثابتة، مفيش تتبّع.
    """
    from PIL import Image, ImageFilter
    import numpy as np
    with Image.open(path) as im0:
        im = im0.convert('L')
    W, H = im.size
    tw, th = target
    fill = max(tw / float(W), th / float(H))
    win_w = min(W, int(round(tw / fill)))
    win_h = min(H, int(round(th / fill)))
    g = np.asarray(im.filter(ImageFilter.FIND_EDGES), dtype=float)
    mask = g >= np.percentile(g, top)
    total = float(mask.sum())
    if total == 0:
        return None

    def best_window():
        if win_w < W:                       # قص عرضي
            cols = mask.sum(axis=0)
            cs = np.concatenate([[0.0], np.cumsum(cols)])
            step = max(1, int(W * step_pct / 100))
            best, bx = -1.0, 0
            for x in range(0, W - win_w + 1, step):
                got = cs[x + win_w] - cs[x]
                if got > best:
                    best, bx = got, x
            center = cs[(W - win_w) // 2 + win_w] - cs[(W - win_w) // 2]
            return bx, 0, best, center, 'عرضي'
        if win_h < H:                       # قص طولي
            rows = mask.sum(axis=1)
            cs = np.concatenate([[0.0], np.cumsum(rows)])
            step = max(1, int(H * step_pct / 100))
            best, by = -1.0, 0
            for y in range(0, H - win_h + 1, step):
                got = cs[y + win_h] - cs[y]
                if got > best:
                    best, by = got, y
            center = cs[(H - win_h) // 2 + win_h] - cs[(H - win_h) // 2]
            return 0, by, best, center, 'طولي'
        return 0, 0, total, total, 'مفيش قص'

    bx, by, best, center, axis = best_window()
    return {'file': os.path.basename(path), 'size': '%dx%d' % (W, H), 'axis': axis,
            'window': '%dx%d' % (win_w, win_h),
            'window_pct': round(100.0 * (win_w if axis == 'عرضي' else win_h)
                                / (W if axis == 'عرضي' else H), 1),
            'center_pct': round(100.0 * center / total, 1),
            'best_pct': round(100.0 * best / total, 1),
            'x': bx, 'y': by, 'full': (bx == 0 and by == 0 and win_w == W and win_h == H)}


def crop_to(path, out_path, rect):
    """بيقص الصورة على النافذة ويكتبها — نفس اللي الرندر بيعمله، بس بمكان مختار."""
    from PIL import Image
    with Image.open(path) as im:
        im.crop((rect['x'], rect['y'], rect['x'] + int(rect['window'].split('x')[0]),
                 rect['y'] + int(rect['window'].split('x')[1]))).save(out_path)
    return out_path


def analyse(path, target=(1080, 1920)):
    return choose(path, target)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--target', default='1080x1920')
    ap.add_argument('--strict', action='store_true',
                    help='يوقف (3) لو المكسب نسبةً للحد الهندسي صغير')
    ap.add_argument('--min-delta', type=float, default=3.0,
                    help='أقل مكسب مقبول عن النص (نقاط مئوية)')
    ap.add_argument('--min-gain', type=float, default=1.2,
                    help='أقل نسبة بين الكادر الذكي والنافذة لو المحتوى موزّع بالتساوي')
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
            pos = ('x=%.0f%%' % (100.0 * r['x'] / int(r['size'].split('x')[0]))
                   if r['axis'] == 'عرضي' else 'y=%.0f%%' % (100.0 * r['y'] / int(r['size'].split('x')[1])))
            print('   %-16s %-11s %-6s نص %.0f%% · ذكي %.0f%% (%s)'
                  % (r['file'], r['size'], r['axis'], r['center_pct'], r['best_pct'], pos))
    # العتبة نسبةً للحد الهندسي: النافذة لوحدها بتحدد أقصى حاجة ممكنة. محتوى
    # موزّع بالتساوي = النافذة بتحوّي نفس نسبتها من العرض. المكسب الحقيقي هو
    # اللي بيعدّي النسبة دي بفارق واضح.
    uniform = sum(r['window_pct'] for r in rows) / len(rows)
    gain = b / uniform if uniform else 0
    delta = b - c
    print('  الحد الهندسي (محتوى موزّع) %.0f%% · المكسب %.2f× · الفرق عن النص %.0f نقطة'
          % (uniform, gain, delta))
    if a.strict and (gain < a.min_gain or delta < a.min_delta):
        print('STOP: المكسب %.2f× (المطلوب %.2f) أو الفرق %.0f نقطة (المطلوب %.0f)'
              % (gain, a.min_gain, delta, a.min_delta))
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())

def classify(path):
    """نوع الصورة: card · part · scene — والقرار بيتغير على أساسه.

    - **card**: كارت متجمّع (صورة جوّه إطار + عنوان). علامته: شريط لون واحد
      غامق بياخد جزء كبير من صورة عريضة. **القص بيموّت العنوان.**
    - **part**: صورة قطعة على خلفية سادة. علامته: لون الخلفية (من الحدود) بيغطي
      نسبة كبيرة من الصورة.
    - **scene**: الباقي — عربية في سياق، لقطة شارع، محرك في مكانه.
    - **المجهول → part** (أي: `fit`). الأمان الافتراضي: مفيش قص لحاجة منعرفّهاش.
    """
    from PIL import Image
    import numpy as np
    with Image.open(path) as im0:
        im = im0.convert('RGB')
    W, H = im.size
    a = np.asarray(im, dtype=np.int16)

    # ١) كارت متجمّع: عمود على جنب لونه ثابت تقريباً
    band = a[:, :int(W * 0.45)]
    flat = (band.std(axis=2) < 12).mean()
    dark = (band.mean(axis=2) < 70).mean()
    if W > H and flat > 0.55 and dark > 0.45:
        return {'kind': 'card', 'why': 'شريط لون ثابت بياخد %.0f%% من الجناب' % (100 * flat),
                'size': '%dx%d' % (W, H)}

    # ٢) قطعة على خلفية سادة: لون الحدود بيغطي نسبة كبيرة
    border = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    dom = np.median(border, axis=0)
    near = (np.abs(a - dom).max(axis=2) < 18).mean()
    if near > 0.35:
        return {'kind': 'part', 'why': 'الخلفية السادة %.0f%% من الصورة' % (100 * near),
                'size': '%dx%d' % (W, H)}

    return {'kind': 'scene', 'why': 'محتوى متنوع — مفيش خلفية سادة ولا شريط كارت',
            'size': '%dx%d' % (W, H)}


def policy(path, target):
    """إيه اللي يتعمل بالصورة: قص ذكي · ملاءمة على بيج · أو مفيش حاجة."""
    c = classify(path)
    if c['kind'] == 'scene':
        r = choose(path, target)
        if r and not r['full'] and (r['best_pct'] - r['center_pct']) >= 3.0:
            c['action'] = 'smart_crop'
            c['rect'] = r
            return c
        c['action'] = 'cover'
        return c
    c['action'] = 'fit'
    return c


def fit_to(path, out_path, target, cream=(246, 240, 228)):
    """الصورة كاملة على خلفية بلون القناة — مفيش قص."""
    from PIL import Image
    tw, th = target
    with Image.open(path) as im0:
        im = im0.convert('RGB')
    W, H = im.size
    scale = min(tw / float(W), th / float(H))
    nw, nh = max(1, int(W * scale)), max(1, int(H * scale))
    canvas = Image.new('RGB', (tw, th), tuple(cream))
    canvas.paste(im.resize((nw, nh), Image.LANCZOS), ((tw - nw) // 2, (th - nh) // 2))
    canvas.save(out_path)
    return {'file': os.path.basename(path), 'action': 'fit', 'out': out_path,
            'image_pct': round(100.0 * nw * nh / (tw * th))}
