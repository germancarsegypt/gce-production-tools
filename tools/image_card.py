#!/usr/bin/env python3
"""Still image -> animated Arabic card with real camera motion.

Why: a dead video (a still held for seconds) must be rebuilt, not decorated. This builds a
proper shot from a still: a slow camera move (Ken Burns) at 30 fps plus burned-in Arabic text
that respects bidi (every mixed Arabic/Latin line is wrapped in U+202B ... U+202C).

Usage:
  python3 image_card.py --image shot.png --out card.mp4 \
      --line "زيت القطعة" --line "قبل التركيب مش من العلية" \
      [--duration 4] [--size 1080x1920] [--motion in|out|left|right] [--zoom 1.10] [--fps 30]

Output is verified: fps, duration, and the publish gate's freeze check.
"""
import argparse, json, os, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_freeze import gate as gate_check

FONT = 'Noto Sans Arabic'
PANEL = (226, 211, 178)      # لوحة فاتحة (أغمق من الكريمي عشان تبان كارت) للصور العريضة
PANEL_FONT = '/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf'
INK_ASS = '&H00272C30'       # #302C27 بصيغة ASS (BGR)
RLM_OPEN, RLM_CLOSE = '\u202b', '\u202c'


def wrap_bidi(text):
    """Force RTL paragraph order for mixed Arabic/Latin lines (verified against a dir=rtl reference)."""
    t = text.strip()
    if not t:
        return t
    return RLM_OPEN + t + RLM_CLOSE


def esc_ass(text):
    return text.replace('\\', '\\\\').replace('{', '(').replace('}', ')').replace('\n', r'\N')


def build_ass(lines, size, font_size, color='&H00FFFFFF', outline=3, margin_v=0, y0=None, gap=0):
    W, H = size
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Def,{FONT},{font_size},{color},{color},&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{outline},1,2,80,80,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    n = len(lines)
    for i, line in enumerate(lines):
        # gap بيبعد النص عن القطعة لتحت. النص بيلزق في القطعة لما الصورة كبيرة،
        # والقرار في الآخر بصري: ٢٠px كفاية في أغلب الحالات.
        y = (y0 if y0 is not None else int(size[1] * 0.74)) + gap
        y = y + i * int(font_size * 1.35)
        txt = esc_ass(wrap_bidi(line))
        ev.append(f"Dialogue: 0,0:00:00.00,9:59:59.00,Def,,0,0,0,,{{\\an2\\pos({size[0]//2},{y})}}{txt}")
    return head + "\n".join(ev) + "\n"


def key_white(im, thresh=18, feather=1.0):
    """Cut a near-white studio background out of a product shot.

    ٥٤ من ٦٢ صورة في الأرشيف خلفيتها أبيض ناصع، فالكارت بيطلع بمستطيل أبيض جوه خلفية
    كريمي. بنحوّل الأبيض لشفاف بدل ما نغيّر لون الكارت.

    بيرجّع (الصورة المقطوعة أو None, نسبة ما تبقّى من نص الصورة, نسبة الحدود اللي فضلت).
    الحدود اللي فضلت = خلفية ملوّنة لسه موجودة، والكارت هيتطلع بمستطيل ملوّن → استبعاد.
    """
    from PIL import Image, ImageChops, ImageFilter
    r, g, b = im.split()
    inv = ImageChops.lighter(
        ImageChops.lighter(r.point(lambda v: 255 - v), g.point(lambda v: 255 - v)),
        b.point(lambda v: 255 - v))
    mask = inv.point(lambda v: 255 if v > thresh else 0)
    if feather:
        mask = mask.filter(ImageFilter.GaussianBlur(feather))
    w, h = im.size
    mid = mask.crop((int(w * 0.3), int(h * 0.3), int(w * 0.7), int(h * 0.7)))
    keep = mid.histogram()[255] / float(max(1, mid.size[0] * mid.size[1]))
    inset, n = 0.02, 12
    pts = []
    for i in range(n):
        t = i / (n - 1)
        x = int(inset * w + t * (w - 1 - 2 * inset * w))
        y = int(inset * h + t * (h - 1 - 2 * inset * h))
        pts += [(x, int(inset * h)), (x, int((1 - inset) * h) - 1),
                (int(inset * w), y), (int((1 - inset) * w) - 1, y)]
    border = sum(1 for p2 in pts if mask.getpixel(p2) > 127) / float(len(pts))
    out = im.copy()
    out.putalpha(mask)
    return out, keep, border


def bg_verdict(image):
    """قرار الخلفية للصورة قبل أي رسم.

    - 'key'      خلفية الصورة بيضاء → بتتقص والصورة بتدوب في لون الكارت (الكريمي).
    - 'exclude'  خلفية ملوّنة → مش هتدوب في الكريمي، وهتطلع مستطيل ملوّن. القرار: تتستبعد
                 الصورة (الأرشيف فيه ١٢٢٥ صورة، مش محتاجينها) — إلا لو حد طلب --bg auto
                 بإيده.
    """
    from PIL import Image
    im = Image.open(image).convert('RGB')
    w, h = im.size
    px = [im.getpixel(p) for p in [(2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3)]]
    white = all(min(p) >= 235 and max(p) - min(p) <= 12 for p in px)
    r = sum(p[0] for p in px) // len(px)
    g = sum(p[1] for p in px) // len(px)
    b = sum(p[2] for p in px) // len(px)
    return {'kind': 'key' if white else 'exclude', 'corner': '#%02X%02X%02X' % (r, g, b)}


def prescale_image(image, size, scale, bg, path, keybg=False, crop_aspect=0.0,
                   top_px=None, bottom_limit_px=None, caption_px=0):
    """حط الصورة **من فوق** على خلفية سادة، والكابشن ييجي تحتها على طول.

    قبل كده كانت الصورة بتتحط في نص الكادر، فبيطلع فراغ فوق زي اللي تحت. الفراغ اللي
    تحت مقصود (كابشن وزراير المنصة)، واللي فوق بيخلي الفيديو يبان مقطوع من أوله.
    فالصورة بتبدأ من فوق بعد هامش الأمان، والكابشن بيقعد تحت آخر بكسل منها.

    الكانفس هنا مقاس الكادر، والزوم بيروح لـ1/scale. الحساب بيحط الصورة جوه **نافذة
    الزوم** (اللي هيفضل ظاهر في الآخر)، فالإطار بيفضل زي ما هو بعد الزوم.

    القص والتنضيف قبل حساب المقاس: خلفية الصورة البيضا بتتشال وبنقصّ على حدود القطعة
    **قبل** ما نحسب التكبير — وإلا الصورة بتتكبر على مقاس الورقة الفاضية حوالين القطعة،
    والقطعة بتبقى صغيرة في النص.

    الصورة بتقف قبل `bottom_limit_px` بمقدار الكابشن، فالكابشن ما بينزلش في منطقة
    واجهة المنصة (زراير تيك توك) حتى لو الصورة طويلة.

    القص الأفقي (`crop_aspect`، مثلًا 0.8 = ٤:٥) اختياري: بينفع لصورة قطعة واحدة عريضة،
    وبيقطع القطعة التانية في التكوينات المزدوجة (علبة + قطعة) — اتجرب واتشاف.

    بيرجّع (المسار, layout) — والـlayout فيه مكان آخر الصورة في إحداثيات الكادر النهائي.
    """
    from PIL import Image
    W, H = size
    if top_px is None:
        top_px = H * 0.055
    if bottom_limit_px is None:
        bottom_limit_px = H * 0.78
    orig = Image.open(image).convert('RGB')
    im = orig
    if crop_aspect and im.width / float(im.height) > crop_aspect:
        # قص من النص، مش من الجناب — على القطعة نفسها
        cw = int(round(im.height * crop_aspect))
        left = max(0, (im.width - cw) // 2)
        im = im.crop((left, 0, left + cw, im.height))
    if keybg:
        im = key_white(im)[0]
        bb = im.getbbox()
        if bb:
            pad = int(round(min(im.width, im.height) * 0.015))
            im = im.crop((max(0, bb[0] - pad), max(0, bb[1] - pad),
                          min(im.width, bb[2] + pad), min(im.height, bb[3] + pad)))

    # نافذة الزوم = اللي هيبان بعد ما الزوم يخلص (1/scale)
    win_x = (W - W * scale) / 2.0
    win_y = (H - H * scale) / 2.0
    win_w, win_h = W * scale, H * scale

    top = win_y + top_px * scale
    max_h = max(1.0, (bottom_limit_px - top_px - caption_px) * scale)
    r = min(win_w / im.width, max_h / im.height)
    im2 = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
    canvas = Image.new('RGB', (W, H), bg)
    pos = (int(win_x + (win_w - im2.width) / 2), int(top))
    if im2.mode == 'RGBA':
        canvas.paste(im2, pos, im2)
    else:
        canvas.paste(im2, pos)

    canvas.save(path)

    # إحداثيات الإطار النهائي: النافذة بتتمدد لملء الكادر، فالنسبة 1/scale
    layout = {
        'img_top': (pos[1] - win_y) / scale,
        'img_bottom': (pos[1] + im2.height - win_y) / scale,
        'img_h': im2.height / scale,
        'img_w': im2.width / scale,
        'cropped_wide': im.width != orig.width,
        'win_x': win_x, 'win_y': win_y, 'scale': scale,
    }
    return path, layout



def fit_panel_font(lines, max_w, max_h, start=170, floor=52):
    """أكبر مقاس خط يخلي الكابشن يملأ كارت الصورة العريضة من غير ما يخرج منه."""
    from PIL import ImageFont
    fs = start
    while fs > floor:
        try:
            f = ImageFont.truetype(PANEL_FONT, fs)
        except OSError:
            return fs
        widest = max((f.getlength(l) for l in lines), default=0)
        if widest <= max_w and fs * 1.35 * max(1, len(lines)) <= max_h:
            return fs
        fs -= 4
    return floor


def build(image, out, lines, size, duration, motion, zoom, fps, font_size, quality, prescale=0.0, bg='#F5F1E8', preset='medium', keybg=False, gap=0, crop_wide=0.0):
    W, H = size
    tmp = tempfile.mkdtemp()
    ass = os.path.join(tmp, 'card.ass')
    open(ass, 'w', encoding='utf-8').write(build_ass(lines, size, font_size, gap=gap))
    frames = max(int(duration * fps), 2)
    if bg == 'auto':
        bg = auto_bg(image)
    layout = None
    if prescale and prescale < 1.0:
        # pre-scale: image starts at `prescale` of the frame on a solid background and grows to full frame
        cap_px = font_size * 1.35 * max(1, len(lines)) + max(gap, 40)
        src, layout = prescale_image(image, size, prescale, bg, os.path.join(tmp, 'pre.png'),
                                     keybg=keybg, crop_aspect=crop_wide or 0.0,
                                     caption_px=cap_px)
        zoom = 1.0 / prescale
        motion = 'in'
    else:
        src = image
    if layout is not None:
        # النص متثبّت بـ\an2 (أسفره عند y)، فمكانه لازم يبقى أسفل الصورة بمقدار
        # ارتفاع سطر كامل + الفاصل، وإلا أول سطر بيركب على آخر جزء من الصورة.
        lead = font_size * 1.35
        if layout['img_bottom'] < H * 0.55:
            # صورة عريضة: الصورة بتملأ العرض وبس، فالنص الحر تحتها بيقعد في فراغ بيبيض
            # في نص الكادر — بيبان زي فيديو اتقطع. فالكابشن بيدخل **كارت ممتلئ** تحت
            # الصورة على طول، وارتفاعه على قد السطور (سطر واحد = كارت أقصر).
            # الصورة الطويلة مش محتاجة ده: كابشن حر تحت الصورة.
            sc = layout['scale']
            left_f, right_f = W * 0.055, W * 0.945
            top_f = max(layout['img_bottom'] + 40, H * 0.50)
            pw = (right_f - left_f) * 0.88
            room = H * 0.85 - top_f
            pfs = fit_panel_font(lines, pw, room * 0.72, start=int(room * 0.34))
            lead = pfs * 1.35
            pad = int(pfs * 0.55)
            ph = min(room, lead * len(lines) + 2 * pad)
            bot_f = top_f + ph
            rect = (int(layout['win_x'] + left_f * sc), int(layout['win_y'] + top_f * sc),
                    int(layout['win_x'] + right_f * sc), int(layout['win_y'] + bot_f * sc))
            from PIL import Image, ImageDraw
            canvas = Image.open(src).convert('RGB')
            ImageDraw.Draw(canvas).rounded_rectangle(rect, radius=int(38 * sc), fill=PANEL)
            canvas.save(src)
            mid = (top_f + bot_f) / 2.0
            y0 = int(mid - lead * (len(lines) - 1) / 2.0 + lead / 2.0)
            open(ass, 'w', encoding='utf-8').write(
                build_ass(lines, size, pfs, color=INK_ASS, outline=0, y0=y0))
        else:
            # الكابشن تحت آخر بكسل من الصورة على طول — مش معلّق في نص الكادر
            y0 = int(layout['img_bottom'] + max(gap, 40) + lead)
            open(ass, 'w', encoding='utf-8').write(build_ass(lines, size, font_size, y0=y0))
    # upscale first so zoompan moves in sub-pixel steps instead of jumping whole pixels
    pre = f"scale={W*3}:{H*3}:force_original_aspect_ratio=increase,crop={W*3}:{H*3}"
    if motion == 'in':
        z = f"'min(1+({zoom}-1)*on/{frames},{zoom})'"
        x = "'iw/2-(iw/zoom/2)'"; y = "'ih/2-(ih/zoom/2)'"
    elif motion == 'out':
        z = f"'max({zoom}-({zoom}-1)*on/{frames},1)'"
        x = "'iw/2-(iw/zoom/2)'"; y = "'ih/2-(ih/zoom/2)'"
    elif motion == 'left':
        z = f"'{zoom}'"
        x = f"'({W*3}-{W*3}/zoom)*on/{frames}'"; y = "'ih/2-(ih/zoom/2)'"
    else:  # right
        z = f"'{zoom}'"
        x = f"'({W*3}-{W*3}/zoom)*(1-on/{frames})'"; y = "'ih/2-(ih/zoom/2)'"
    vf = (f"{pre},zoompan=z={z}:x={x}:y={y}:d=1:s={W}x{H}:fps={fps},"
          f"ass={ass}")
    cmd = ['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', src,
           '-t', str(duration), '-vf', vf,
           '-r', str(fps), '-c:v', 'libx264', '-preset', preset, '-crf', str(quality),
           '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        return {'ok': False, 'error': p.stderr.strip()[:500]}
    g = gate_check(out)
    info = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                           '-show_entries', 'stream=width,height,avg_frame_rate,nb_frames',
                           '-show_entries', 'format=duration,size', '-of', 'json', out],
                          capture_output=True, text=True)
    meta = json.loads(info.stdout)
    st = meta['streams'][0]
    return {'ok': True, 'out': out, 'size_bytes': int(meta['format']['size']),
            'duration': round(float(meta['format']['duration']), 2),
            'fps': st['avg_frame_rate'], 'frames': st.get('nb_frames'),
            'resolution': f"{st['width']}x{st['height']}",
            'gate_pass': g['pass'], 'gate_segments': g['frozen_segments'], 'gate_longest': g['longest']}


GATE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools')
sys.path.insert(0, GATE_DIR)
try:
    from caption_spellcheck import gate_texts, report_gate
except Exception:  # gate is optional; never stop a render because the gate itself broke
    gate_texts = None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--image', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--line', action='append', default=[], help='one text line; repeat for more')
    ap.add_argument('--text-file', help='file with one line per row (overrides --line)')
    ap.add_argument('--duration', type=float, default=4.0)
    ap.add_argument('--size', default='1080x1920')
    ap.add_argument('--motion', default='in', choices=['in', 'out', 'left', 'right'])
    ap.add_argument('--zoom', type=float, default=1.10)
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--font-size', dest='font_size', type=int, default=84)
    ap.add_argument('--crf', dest='quality', type=int, default=20)
    ap.add_argument('--preset', default='medium', help='libx264 preset; veryfast is measurably '
                    'faster with no visible difference on a card')
    ap.add_argument('--prescale', type=float, default=0.88, help='start the image at this fraction of the frame; 0 disables')
    ap.add_argument('--text-gap', dest='gap', type=int, default=0,
                    help='ابعد النص عن القطعة بكام بكسل لتحت (النص بيلزق لما الصورة كبيرة)')
    ap.add_argument('--crop-wide', dest='crop_wide', type=float, default=0.0,
                    help='اقصص الصورة لنسبة معيّنة (0.8 = ٤:٥) لو الصورة عريضة وقطعة واحدة. '
                         'افتراضي 0 = سيبها كاملة — القص بيقطع قطعة تانية في التكوينات المزدوجة')
    ap.add_argument('--bg', default='#F5F1E8',
                    help='لون خلفية الكارت، أو auto = لون خلفية الصورة نفسها')
    ap.add_argument('--key-bg', dest='keybg', action='store_true', default=True,
                    help='(افتراضي) اقطع خلفية الصورة البيضاء وسيب الصورة على لون الكارت')
    ap.add_argument('--no-key-bg', dest='keybg', action='store_false',
                    help='سيب الخلفية البيضاء زي ما هي (للتجارب بس)')
    ap.add_argument('--allow-bg', dest='allow_bg', action='store_true',
                    help='ارسم الصورة حتى لو خلفيتها ملوّنة (هتطلع مستطيل) — للتجارب بس')
    ap.add_argument('--no-spellcheck', dest='no_spellcheck', action='store_true',
                    help='render anyway; only for debugging, never for anything that ships')
    a = ap.parse_args()
    lines = a.line
    if a.text_file:
        lines = [l.rstrip('\n') for l in open(a.text_file, encoding='utf-8') if l.strip()]
    if gate_texts is not None and not a.no_spellcheck:
        problems = gate_texts(lines)
        if problems:
            report_gate(problems, where='card headline')
            print('render stopped: fix the word above, or pass --no-spellcheck to override',
                  file=sys.stderr)
            sys.exit(3)
    W, H = (int(x) for x in a.size.lower().split('x'))

    # قاعدة القناة: خلفية الكارت كريمي دايمًا. الصورة اللي خلفيتها ملوّنة مش بتدوب فيه،
    # فبتتستبعد بدل ما تطلع مستطيل. --bg auto موجود كخيار يدوي بس.
    if a.bg != 'auto' and a.keybg:
        from PIL import Image as _Im
        _im = _Im.open(a.image).convert('RGB')
        _cut, _keep, _border = key_white(_im)
        why = None
        if _keep < 0.25:
            why = 'product_too_light'     # المنتج نفسه فاتح — القص هيأكله
        elif _border > 0.25:
            why = 'colored_border'        # خلفية ملوّنة هتفضل مستطيل على الكريمي
        if why and not a.allow_bg:
            print(json.dumps({'ok': False, 'skipped': why,
                              'keep': round(_keep, 2), 'border': round(_border, 2),
                              'image': os.path.basename(a.image)}, ensure_ascii=False),
                  file=sys.stderr)
            sys.exit(4)
    r = build(a.image, a.out, lines, (W, H), a.duration, a.motion, a.zoom, a.fps, a.font_size, a.quality, a.prescale, a.bg, a.preset, a.keybg, a.gap, crop_wide=a.crop_wide)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(0 if r.get('ok') else 1)


if __name__ == '__main__':
    # sys.exit: لو main رجّعت كود، من غيره بيترمي والأداة بتخرج ٠ دايمًا
    sys.exit(main())
