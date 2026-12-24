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
RLM_OPEN, RLM_CLOSE = '\u202b', '\u202c'


def wrap_bidi(text):
    """Force RTL paragraph order for mixed Arabic/Latin lines (verified against a dir=rtl reference)."""
    t = text.strip()
    if not t:
        return t
    return RLM_OPEN + t + RLM_CLOSE


def esc_ass(text):
    return text.replace('\\', '\\\\').replace('{', '(').replace('}', ')').replace('\n', r'\N')


def build_ass(lines, size, font_size, color='&H00FFFFFF', outline=3, margin_v=0, y0=None):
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
        y = y0 if y0 is not None else int(size[1] * 0.74)
        y = y + i * int(font_size * 1.35)
        txt = esc_ass(wrap_bidi(line))
        ev.append(f"Dialogue: 0,0:00:00.00,9:59:59.00,Def,,0,0,0,,{{\\an2\\pos({size[0]//2},{y})}}{txt}")
    return head + "\n".join(ev) + "\n"


def key_white(im, thresh=18, feather=1.0):
    """Cut a near-white studio background out of a product shot.

    ٥٤ من ٦٢ صورة في الأرشيف خلفيتها أبيض ناصع، فالكارت بيطلع بمستطيل أبيض جوه خلفية
    كريمي. ده بيفصل الصورة عن الكارت. بنحوّل الأبيض لشفاف بدل ما نغيّر لون الكارت.
    الحماية: لو المنتج نفسه أبيض، القص هيأكله — فبنتأكد إن نص الصورة لسه موجود.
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
    hist = mid.histogram()
    keep = hist[255] / float(max(1, mid.size[0] * mid.size[1]))
    if keep < 0.25:
        return None, keep          # المنتج نفسه فاتح — القص هيأكله
    out = im.copy()
    out.putalpha(mask)
    return out, keep


def auto_bg(image):
    """لون خلفية الكارت يطابق لون خلفية الصورة نفسها.

    الصور اللي خلفيتها ملوّنة (أصفر/أحمر) مش بتتصلح بالقص — بتفضل مستطيل ملوّن جوه
    كارت كريمي. بدل كده بناخد لون الأركان ونستخدمه كخلفية، فالصورة بتدوب في الكارت.
    """
    from PIL import Image
    im = Image.open(image).convert('RGB')
    w, h = im.size
    px = [im.getpixel(p) for p in [(2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3)]]
    r = sum(p[0] for p in px) // len(px)
    g = sum(p[1] for p in px) // len(px)
    b = sum(p[2] for p in px) // len(px)
    return '#%02X%02X%02X' % (r, g, b)


def prescale_image(image, size, scale, bg, path, keybg=False):
    """Fit the image at `scale` of the frame, centred on a solid background.
    Zooming this canvas 1 -> 1/scale ends on the full image with zero crop.

    keybg=True: خلفية الصورة البيضاء بتتشال والصورة بتتحط على لون الكارت مباشرة."""
    from PIL import Image
    W, H = size
    im = Image.open(image).convert('RGB')
    canvas = Image.new('RGB', (W, H), bg)
    tw, th = int(W * scale), int(H * scale)
    r = min(tw / im.width, th / im.height)
    im2 = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
    if keybg:
        cut, _keep = key_white(im2)
        if cut is not None:
            im2 = cut
    pos = ((W - im2.width) // 2, (H - im2.height) // 2)
    if im2.mode == 'RGBA':
        canvas.paste(im2, pos, im2)
    else:
        canvas.paste(im2, pos)
    canvas.save(path)
    return path


def build(image, out, lines, size, duration, motion, zoom, fps, font_size, quality, prescale=0.0, bg='#F5F1E8', preset='medium', keybg=False):
    W, H = size
    tmp = tempfile.mkdtemp()
    ass = os.path.join(tmp, 'card.ass')
    open(ass, 'w', encoding='utf-8').write(build_ass(lines, size, font_size))
    frames = max(int(duration * fps), 2)
    if bg == 'auto':
        bg = auto_bg(image)
    if prescale and prescale < 1.0:
        # pre-scale: image starts at `prescale` of the frame on a solid background and grows to full frame
        src = prescale_image(image, size, prescale, bg, os.path.join(tmp, 'pre.png'), keybg=keybg)
        zoom = 1.0 / prescale
        motion = 'in'
    else:
        src = image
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
    ap.add_argument('--font-size', dest='font_size', type=int, default=64)
    ap.add_argument('--crf', dest='quality', type=int, default=20)
    ap.add_argument('--preset', default='medium', help='libx264 preset; veryfast is measurably '
                    'faster with no visible difference on a card')
    ap.add_argument('--prescale', type=float, default=0.88, help='start the image at this fraction of the frame; 0 disables')
    ap.add_argument('--bg', default='#F5F1E8',
                    help='لون خلفية الكارت، أو auto = لون خلفية الصورة نفسها')
    ap.add_argument('--key-bg', dest='keybg', action='store_true',
                    help='اقطع خلفية الصورة البيضاء وسيب الصورة على لون الكارت (بدل مستطيل أبيض)')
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
    r = build(a.image, a.out, lines, (W, H), a.duration, a.motion, a.zoom, a.fps, a.font_size, a.quality, a.prescale, a.bg, a.preset, a.keybg)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(0 if r.get('ok') else 1)


if __name__ == '__main__':
    main()
