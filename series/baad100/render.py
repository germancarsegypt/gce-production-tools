# -*- coding: utf-8 -*-
"""
«بعد ١٠٠ ألف» — card + video renderer (channel style).

Style rules baked in (from channel-content.md + ep1 v2 that main reviewed):
  * 1080x1920, workshop photo fills the frame, blurred, darkened, warm tint
  * one dark card, mid-frame (not top), gold hairline, tag INSIDE the card
  * white logo bottom-left, 173px wide, above the TikTok caption zone
  * no Latin words inside Arabic card text (model codes written in Arabic)
  * everything stays clear of the TikTok right rail and bottom caption

Usage:
  python3 render.py cards  specs/ep2.json                 # PNG cards only
  python3 render.py video  specs/ep2.json --wav x.wav     # cards + timing + mp4
"""
import argparse, json, os, re, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
_OLD_ROOT = "/workspace/gce/"


def _p(path):
    """مسار الملف من جوه الشجرة — مش من الساندبوكس اللي اتبنت فيه.

    كل ملفات السلسلة في `series/baad100/`. أي مسار مطلق لـ`/workspace/gce/`
    (بقايا الساندبوكس) بيتحوّل لمسار نسبي من هنا، وأي مسار نسبي بيتقرا من هنا.
    """
    if not path:
        return path
    if path.startswith(_OLD_ROOT):
        path = path[len(_OLD_ROOT):]
    return path if os.path.isabs(path) else os.path.join(HERE, path)


W, H = 1080, 1920
GOLD = (200, 162, 74)
WHITE = (242, 239, 233)
MUTED = (154, 149, 140)
SUB = (216, 211, 200)      # sub line: readable on a phone over a dark card
TAG = (240, 205, 122)      # series badge: bright gold, higher contrast than the panel gold
RED = (214, 74, 62)        # danger card accent (ep23 onward)
ACCENTS = {"gold": GOLD, "red": RED, "white": WHITE}

# Cairo has the Arabic-Indic digits the Noto faces drop; one family, three weights
CAIRO = os.path.join(HERE, "assets", "fonts", "Cairo.ttf")
WEIGHT = {"black": "Black", "bold": "Bold", "regular": "Regular"}
FBL, FB, FR, FK = "black", "bold", "regular", "black"

# panel: centred, right edge at 960 keeps clear of the TikTok button rail
PX0, PX1 = 120, 960
PY0, PY1 = 470, 1370
PAD = 56
LOGO_W = 173
LOGO_BOTTOM = 1500
PANEL_MAX_BOTTOM = 1300   # keeps the card clear of the channel mark at LOGO_BOTTOM

STYLES = {
    "big":  (FBL, 170, WHITE, 26),
    "head": (FB, 93, WHITE, 14),
    "gold": (FBL, 84, GOLD, 12),
    "sub":  (FB, 60, SUB, 14),
    "cap":  (FB, 44, SUB, 6),
    "warn": (FBL, 84, RED, 12),    # red: danger / exception
    "norm": (FB, 60, WHITE, 14),   # white: plain statement
}

FONTS = {}


def font(path, size):
    key = (path, size)
    if key not in FONTS:
        f = ImageFont.truetype(CAIRO, size)
        w = WEIGHT.get(path)
        if w:
            try:
                f.set_variation_by_name(w)
            except Exception:
                pass
        FONTS[key] = f
    return FONTS[key]


def ar_kwargs():
    return dict(direction="rtl", language="ar")


_MISSING = {}


def missing_glyphs(text, fpath):
    """Characters the font cannot draw. A tofu box must never reach a card."""
    if fpath not in _MISSING:
        f = font(fpath, 60)
        _MISSING[fpath] = bytes(f.getmask("\ufffc"))
    ref = _MISSING[fpath]
    f = font(fpath, 60)
    bad = []
    for ch in set(text):
        if ch == " ":
            continue
        if bytes(f.getmask(ch)) == ref:
            bad.append(ch)
    return sorted(bad)


def tw(d, text, f):
    return d.textlength(text, font=f, **ar_kwargs())


def wrap(d, text, f, max_w):
    words = text.split()
    lines, cur = [], ""
    for w_ in words:
        cand = (cur + " " + w_).strip()
        if tw(d, cand, f) <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines


def wrap2(d, text, f, max_w):
    """Two lines split at the point that balances them."""
    words = text.split()
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        wa, wb = tw(d, a, f), tw(d, b, f)
        if wa <= max_w and wb <= max_w:
            score = abs(wa - wb)
            if best is None or score < best[0]:
                best = (score, [a, b])
    return best[1] if best else None


def fit(d, text, fpath, start, max_w, max_lines=2, floor=44):
    pref = max(floor, int(start * 0.75), 20)
    # 1) one line, shrinking only to 75% of the design size
    for size in range(start, pref - 1, -4):
        f = font(fpath, size)
        if tw(d, text, f) <= max_w:
            return f, [text]
    # 2) one line, all the way down to the floor
    for size in range(pref - 4, floor - 1, -4):
        f = font(fpath, size)
        if tw(d, text, f) <= max_w:
            return f, [text]
    # 3) two balanced lines at the largest size that works
    if max_lines >= 2:
        for size in range(start, floor - 1, -4):
            f = font(fpath, size)
            lines = wrap2(d, text, f, max_w)
            if lines:
                return f, lines
    f = font(fpath, floor)
    return f, wrap(d, text, f, max_w)


def background(spec, path=None, gain=1.0):
    """Workshop photo if we have one, otherwise a neutral dark fallback."""
    path = _p(path or spec.get("bg"))
    if path and os.path.exists(path):
        src = Image.open(path).convert("RGB")
        k = max(W / src.width, H / src.height)
        src = src.resize((int(src.width * k + 1), int(src.height * k + 1)), Image.LANCZOS)
        left, top = (src.width - W) // 2, (src.height - H) // 2
        src = src.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(1.1))
        base = np.asarray(src).astype(np.float32)
        yy, xx = np.mgrid[0:H, 0:W]
        base *= gain * (0.86 + 0.10 * (1 - np.abs(yy / H - 0.5) * 2) ** 2)[:, :, None]
        dv = np.sqrt(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H / 2) / (H * 0.62)) ** 2)
        base *= np.clip(1.06 - dv * 0.30, 0.68, 1.0)[:, :, None]
        for i, c in enumerate((1.03, 1.0, 0.95)):
            base[:, :, i] *= c
        # a bright photo would wash the card out: cap the frame's mean luminance
        m = float(base.mean())
        if m > 84.0:
            base *= 84.0 / m
        base += np.random.default_rng(7).normal(0, 2.6, (H, W, 1))
        img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")
    else:
        y = np.linspace(0, 1, H)[:, None]
        base = np.zeros((H, W, 3), dtype=np.float32)
        for i in range(3):
            base[:, :, i] = (10 + 14 * y ** 1.3)[:, 0][:, None]
        base += np.random.default_rng(7).normal(0, 1.6, (H, W, 1))   # breaks 8-bit banding
        img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")
    return img.convert("RGBA")


def panel(img, y0, y1, accent=GOLD):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle([PX0, y0, PX1, y1], radius=44, fill=(8, 8, 9, 236))
    d.rounded_rectangle([PX0, y0, PX1, y1], radius=44, outline=accent + (110,), width=2)
    d.rounded_rectangle([PX0 + 200, y0 - 3, PX1 - 200, y0 + 3], radius=3, fill=accent + (225,))
    img.alpha_composite(ov)
    return img


BADGE_TXT = (228, 226, 220)   # neutral on purpose: red/gold mean things, the badge must not
BADGE_EDGE = (126, 124, 118)


def badge(img, text, cy, accent=None):
    """Source badge: a pill above the card naming the maker document the claim comes from.
    Always neutral - colour carries meaning in this system, the badge carries none."""
    if not text:
        return img
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    f = font(FB, 40)
    t = tw(d, text, f)
    x0, x1 = W / 2 - (t / 2 + 44), W / 2 + (t / 2 + 44)
    d.rounded_rectangle([x0, cy - 40, x1, cy + 40], radius=40,
                        fill=(9, 9, 10, 228), outline=BADGE_EDGE + (200,), width=2)
    d.text((W / 2, cy), text, font=f, fill=BADGE_TXT + (255,), anchor="mm", **ar_kwargs())
    img.alpha_composite(ov)
    return img


def tag(img, text, cy):
    if not text:
        return img
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    f = font(FK, 48)
    t = tw(d, text, f)
    d.text((W / 2, cy), text, font=f, fill=TAG + (255,), anchor="mm", **ar_kwargs())
    for sgn in (-1, 1):
        d.line([W / 2 + sgn * (t / 2 + 34), cy, W / 2 + sgn * (t / 2 + 150), cy],
               fill=TAG + (175,), width=3)
    img.alpha_composite(ov)
    return img


def logo(img, path):
    """The channel mark: cropped out of the square avatar, set on its own soft rounded plate."""
    path = _p(path)
    if not path or not os.path.exists(path):
        return img
    lg = Image.open(path).convert("RGB")
    lum = np.asarray(lg).max(axis=2)
    ys, xs = np.where(lum > 40)
    if len(xs) == 0:
        return img
    pad = 34
    box = (max(0, xs.min() - pad), max(0, ys.min() - pad),
           min(lg.width, xs.max() + pad), min(lg.height, ys.max() + pad))
    lg = lg.crop(box)
    lw = LOGO_W
    lh = max(1, int(lg.height * lw / lg.width))
    lg = lg.resize((lw, lh), Image.LANCZOS).convert("RGBA")
    m = Image.new("L", (lw * 4, lh * 4), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, lw * 4 - 1, lh * 4 - 1], radius=48, fill=255)
    m = m.resize((lw, lh), Image.LANCZOS)
    lg.putalpha(m.point(lambda v: int(v * 0.93)))
    img.alpha_composite(lg, (64, LOGO_BOTTOM - lh))
    return img


NUM_PCT = re.compile("([0-9][0-9.,]*\u066a)")


def pin_numbers(text):
    """Wrap 16.0٪ in an LTR isolate so the sign never jumps to the other side of the digits."""
    return NUM_PCT.sub(chr(0x2066) + r"\1" + chr(0x2069), text)


# any run of Arabic-Indic digits with separators must be one LTR island, or the
# bidi algorithm splits it at the decimal separator and reverses the two halves
# (13.9 -> "9.31" on screen). Wrap digits+separators only, so the sign keeps its
# RTL place outside the isolate.
NUM_AR = re.compile("[\u0660-\u0669\u066b\u066c]+")


def pin_arabic(text):
    return NUM_AR.sub(lambda m: chr(0x2066) + m.group(0) + chr(0x2069), text)


AR_DIGITS = {ord("0") + i: 0x0660 + i for i in range(10)}
AR_DIGITS[ord(",")] = 0x066C
AR_DIGITS[ord(".")] = 0x066B


def to_arabic(text):
    """No Western digits on screen: 205 -> ٢٠٥, 16.0٪ -> ١٦٫٠٪."""
    return text.translate(AR_DIGITS)


def card_density(img):
    a = np.asarray(img.convert("L")).astype(np.float32)
    k = 30
    fr = np.concatenate([a[:k, :].ravel(), a[-k:, :].ravel(), a[:, :k].ravel(), a[:, -k:].ravel()])
    return float((np.abs(a - float(np.median(fr))) > 12).mean())


def card(spec, c, outdir, idx, gain=1.0, save=True):
    scratch = ImageDraw.Draw(Image.new("RGB", (W, H)))
    max_w = (PX1 - PX0) - 2 * PAD

    laid = []
    for ln in c["lines"]:
        # keep "16.0٪" reading number-then-sign on every card, whatever Arabic surrounds it
        ln = dict(ln, t=to_arabic(ln["t"]))   # Cairo keeps the sign right of Arabic-Indic digits; no isolate needed
        fpath, size, color, gap = STYLES[ln.get("k", "head")]
        bad = missing_glyphs(ln["t"], fpath)
        if bad:
            raise ValueError("card %d: font %s cannot draw %r in %r"
                             % (idx + 1, os.path.basename(fpath), bad, ln["t"]))
        f, lines = fit(scratch, ln["t"], fpath, size, max_w,
                       max_lines=1 if size >= 100 else 2,
                       floor=36 if ln.get("k") == "sub" else 44)
        for txt in lines:
            if tw(scratch, txt, f) > max_w:
                raise ValueError("card %d: %r overflows the card at %dpx"
                                 % (idx + 1, txt, f.size))
        asc, desc = f.getmetrics()
        for i, txt in enumerate(lines):
            laid.append([txt, f, color, asc + desc, gap if i == len(lines) - 1 else 6])

    total = sum(h for _, _, _, h, _ in laid) + sum(g for *_, g in laid)
    tag_h = 74 if spec.get("tag") else 0
    body = tag_h + (46 if tag_h else 0) + total
    panel_h = int(body + 2 * 70)
    cy = 930
    y0 = int(cy - panel_h / 2)
    if y0 < 380:
        y0 = 380
    y1 = y0 + panel_h
    # the channel mark sits at LOGO_BOTTOM; the card must never grow into it
    if y1 > PANEL_MAX_BOTTOM:
        y1 = PANEL_MAX_BOTTOM
        y0 = max(360, y1 - panel_h)
        if y0 + panel_h > PANEL_MAX_BOTTOM + 2:
            print("  ! card %d is too tall for the frame (panel_h=%d)" % (idx + 1, panel_h),
                  file=sys.stderr)

    accent = ACCENTS.get(c.get("accent", "gold"), GOLD)
    img = background(spec, c.get("bg"), gain)
    img = panel(img, y0, y1, accent)
    if c.get("badge"):
        by = y0 - 74 if y0 - 74 > 120 else y1 + 74
        img = badge(img, c["badge"], by, accent)
    img = tag(img, spec.get("tag", ""), y0 + 78)
    img = logo(img, spec.get("logo"))
    d = ImageDraw.Draw(img)

    y = y0 + 78 + tag_h + (46 if tag_h else 0)
    for txt, f, color, h, gap in laid:
        asc, desc = f.getmetrics()
        d.text((W / 2, y + asc), txt, font=f, fill=color, anchor="mm", **ar_kwargs())
        y += h + gap

    name = "c%02d" % (idx + 1)
    p = os.path.join(outdir, name + ".png")
    if save:
        img.convert("RGB").save(p)
    return p, len(laid), card_density(img)


def build_cards(spec, outdir, strict=False):
    os.makedirs(outdir, exist_ok=True)
    texts = [ln["t"] for c in spec["cards"] for ln in c["lines"]]
    gate_texts(texts, where=spec["id"], strict=strict)
    paths = []
    for i, c in enumerate(spec["cards"]):
        # density spec: the photo must breathe, so land between 50% and 64%
        best = None
        for gain in (1.0, 1.2, 1.35, 1.5, 1.65, 0.85, 0.7, 0.6, 0.5, 0.42, 0.35):
            p, n, d = card(spec, c, outdir, i, gain, save=False)
            if best is None or abs(d - 0.57) < abs(best[3] - 0.57):
                best = (p, n, gain, d)
            if 0.50 <= d <= 0.64:
                break
        p, n, gain, d = best
        card(spec, c, outdir, i, gain, save=True)
        paths.append(p)
        print("  %s  lines=%d  density=%.1f%%  gain=%.2f" % (os.path.basename(p), n, d * 100, gain))
    return paths


# بوابة الكابشن بتاعت القناة: بتتقرا من متغيّر بيئة أو من الشجرة اللي جنبنا.
# مش موجودة = الرندر بيكمل بتحذير (السلوك القديم نفسه)، بس من غير مسار مطلق
# لساندبوكس مش موجود.
GATE_DIR = (os.environ.get("GCE_GATES_DIR")
            or os.path.join(HERE, "..", "..", "gates"))


def gate_texts(texts, where="", strict=True):
    """Run the shipped Arabic caption gate. strict=True stops the render (exit 3)."""
    if GATE_DIR not in sys.path:
        sys.path.insert(0, GATE_DIR)
    try:
        from caption_spellcheck import gate_texts as _gate, report_gate
    except Exception as exc:                      # a missing gate must be loud, not silent
        print("caption gate unavailable: %s" % exc, file=sys.stderr)
        if strict:
            sys.exit(3)
        return []
    problems = _gate(texts)
    if problems:
        report_gate(problems, where)
        if strict:
            sys.exit(3)
    return problems


def speech_segments(wav):
    """Speech spans from ffmpeg silencedetect, plus the file duration."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-i", wav, "-af",
                          "silencedetect=noise=-34dB:d=0.22", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out)
    if not m:
        raise RuntimeError("cannot read duration of %s" % wav)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    segs, cur = [], 0.0
    for line in out.splitlines():
        if "silence_start:" in line:
            s0 = float(line.split("silence_start:")[1])
            if s0 - cur > 0.15:
                segs.append((cur, s0))
        elif "silence_end:" in line:
            cur = float(line.split("silence_end:")[1].split("|")[0])
    if dur - cur > 0.15:
        segs.append((cur, dur))
    return segs, dur


def card_bounds(spec, segs, dur):
    """Give every card its share of the speaking time, and cut on a pause.

    Each card's target is proportional to the characters on it. We walk the speech segments
    accumulating time until the card's target is met, then cut at the end of that segment, so a
    cut never lands mid-sentence. Every remaining card keeps at least one segment.
    """
    weights = [sum(len(l["t"]) for l in c["lines"]) for c in spec["cards"]]
    total_w = float(sum(weights)) or 1.0
    lens = [e - s for s, e in segs]
    total_speech = sum(lens) or dur
    n = len(weights)

    bounds = [0.0]
    idx = 0
    cum = 0.0          # speech consumed by the cards placed so far
    for i in range(n - 1):
        target = total_speech * weights[i] / total_w
        need = cum + target
        limit = len(segs) - (n - 1 - i)      # leave one segment per card still to come
        while idx + 1 < limit and cum + lens[idx] < need:
            cum += lens[idx]
            idx += 1
        bounds.append(segs[idx][1])
        cum += lens[idx]
        idx += 1
    bounds.append(dur)

    for i in range(1, len(bounds)):
        bounds[i] = max(bounds[i], bounds[i - 1] + 0.6)
    return [round(min(b, dur), 3) for b in bounds]


def silent_bounds(spec, dur):
    """No voice yet: spread the target duration over the cards by how much text each carries."""
    weights = [sum(len(l["t"]) for l in c["lines"]) for c in spec["cards"]]
    total = float(sum(weights)) or 1.0
    bounds = [0.0]
    acc = 0.0
    for w in weights:
        acc += w
        bounds.append(round(acc / total * dur, 3))
    bounds[-1] = dur
    for i in range(1, len(bounds)):
        bounds[i] = max(bounds[i], bounds[i - 1] + 2.2)
    return bounds


def build_silent(spec, cards, dur, out, music=None, zoom=True):
    bounds = silent_bounds(spec, dur)
    seg_dir = os.path.join(os.path.dirname(out), spec["id"] + "_seg")
    os.makedirs(seg_dir, exist_ok=True)
    segs = []
    for i, p in enumerate(cards):
        d = bounds[i + 1] - bounds[i]
        seg = os.path.join(seg_dir, "s%02d.mp4" % (i + 1))
        vf = "scale=1188:2112,format=yuv420p"
        if zoom:
            vf = ("scale=1188:2112,zoompan=z='min(zoom+0.00035,1.035)'"
                  ":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30,format=yuv420p")
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-loop", "1", "-framerate", "30", "-t", "%.3f" % d, "-i", p, "-vf", vf,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                        "-r", "30", seg], check=True)
        segs.append(seg)
    lst = out + ".concat.txt"
    with open(lst, "w", encoding="utf-8") as fh:
        for seg in segs:
            fh.write("file '%s'\n" % seg)
    if music:
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "concat", "-safe", "0", "-i", lst, "-i", music,
                        "-filter_complex", "[1:a]volume=0.14,afade=t=in:st=0:d=1.5,"
                        "afade=t=out:st=%.2f:d=2.0[a]" % max(0.0, dur - 2.0),
                        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
                        "-b:a", "160k", "-shortest", out], check=True)
    else:
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "concat", "-safe", "0", "-i", lst,
                        "-c", "copy", out], check=True)
    return bounds, dur


def build_video(spec, cards, wav, out):
    segs, dur = speech_segments(wav)
    if not segs:
        segs = [(0.0, dur)]
    bounds = card_bounds(spec, segs, dur)

    lst = out + ".concat.txt"          # per-episode, so two renders never share a list
    with open(lst, "w", encoding="utf-8") as fh:
        for i, p in enumerate(cards):
            fh.write("file '%s'\nduration %.3f\n" % (p, bounds[i + 1] - bounds[i]))
        fh.write("file '%s'\n" % cards[-1])

    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "concat", "-safe", "0", "-i", lst, "-i", wav,
                    "-vf", "scale=1080:1920,fps=30,format=yuv420p",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", out], check=True)
    return bounds, dur


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["cards", "video"])
    ap.add_argument("spec")
    ap.add_argument("--wav")
    ap.add_argument("--out")
    ap.add_argument("--outdir")
    ap.add_argument("--dry-run", action="store_true", help="print card timings, do not encode")
    ap.add_argument("--silent", type=float, metavar="SECONDS",
                    help="no voice yet: cut the cards to this duration (e.g. 45)")
    ap.add_argument("--music", help="music bed under a silent cut")
    ap.add_argument("--record", action="store_true",
                    help="caption gate logs only; default for cards is blocking (exit 3)")
    a = ap.parse_args()
    spec = json.load(open(a.spec, encoding="utf-8"))
    outdir = a.outdir or os.path.join(HERE, "out", "cards", spec["id"])
    cards = build_cards(spec, outdir, strict=not a.record)
    if a.mode == "cards":
        print("cards ->", outdir)
        return
    if a.silent:
        out = a.out or os.path.join(HERE, "out", spec["id"] + "-noaudio.mp4")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        bounds, dur = build_silent(spec, cards, a.silent, out, music=a.music)
        print("silent cut ->", out, "%.1fs" % dur)
        print("boundaries:", bounds)
        return
    if not a.wav:
        sys.exit("video mode needs --wav or --silent SECONDS")
    out = a.out or os.path.join(HERE, "out", spec["id"] + ".mp4")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if a.dry_run:
        segs, dur = speech_segments(a.wav)
        print("duration %.2fs, %d speech segments" % (dur, len(segs)))
        print("card boundaries:", card_bounds(spec, segs, dur))
        return
    bounds, dur = build_video(spec, cards, a.wav, out)
    print("video ->", out, "dur=%.2f" % dur)
    print("card boundaries:", bounds)


if __name__ == "__main__":
    main()
