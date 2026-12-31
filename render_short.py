# -*- coding: utf-8 -*-
"""تخطيط رأسي ١٠٨٠×١٩٢٠ · ٢٥ ف/ث — شورتس fline.
كابشن فوق على شريط أسود + كارت صورة مربع + تسميات تحت.

    python3 render_short.py <مجلد الحلقة>

beats.csv: line,dur_s,cap,sub,img,l1,l2,l3,x1,y1,x2,y2,x3,y3,gid
"""
import csv
import json
import os
import random
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 25
FB = "/workspace/gce/fonts/Cairo-Bold.ttf"
FL = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
GOLD = (232, 193, 90)
GREY = (185, 196, 207)
FOOT = (138, 153, 168)
BG_TOP = (34, 48, 60)
BG_BOT = (18, 27, 35)
BAR = (27, 39, 51)
LEAD, GAP, TAIL = 0.4, 0.6, 0.4

CAP_H = 400
IMG_X, IMG_Y, IMG_W, IMG_H = 40, 420, 1000, 1150
LABEL_X, LABEL_YS = 60, (1630, 1720, 1810)
SHOW_AT = (0.4, 1.2, 2.0)
ZOOM_PER_FRAME = 0.0022
MAX_ZOOM_SPAN = 0.30      # اقصى زيادة زووم في اللقطة
MAX_ZOOM_FIG = 0.07       # سقف الزووم على رسمة (هامش المحتوى ٩٠px)
CAPR = None      # CaptionRenderer لما --words يتحدد
STATE = {'t': 0.0}   # الزمن المطلق للفريم (frame() بياخد زمن جوّه اللقطة)
WORDS = None     # {chunk: [words]}


def af(size):
    return ImageFont.truetype(FB, size)


def lf(size):
    return ImageFont.truetype(FL, size)


def background():
    img = Image.new("RGB", (W, H), BG_BOT)
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(BG_TOP[i] + (BG_BOT[i] - BG_TOP[i]) * t) for i in range(3))
        d.line([(0, y), (W, y)], fill=c)
    return img


def cover(im, w, h):
    r = max(w / im.width, h / im.height)
    nw, nh = int(im.width * r + 0.5), int(im.height * r + 0.5)
    im = im.resize((nw, nh), Image.LANCZOS)
    x = (nw - w) // 2
    y = (nh - h) // 2
    return im.crop((x, y, x + w, y + h))


def fit(im, w, h, bg=(247, 242, 232)):
    """الصورة **بتغطي** w×h بالكامل (قص من الوسط) — ممنوع أي شريط خلفية فاضي.

    قاعدة Mohamed ٢٨/١٢: contain بيسيب شريط كريمي فوق وتحت = خلفية فاضية.
    """
    r = max(w / im.width, h / im.height)
    nw, nh = max(w, int(im.width * r + 0.5)), max(h, int(im.height * r + 0.5))
    im2 = im.resize((nw, nh), Image.LANCZOS)
    x = (im2.width - w) // 2
    y = (im2.height - h) // 2
    return im2.crop((x, y, x + w, y + h))


MASKS = {}


def load_masks(path):
    if not os.path.exists(path):
        return
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        MASKS.setdefault(r["img"], []).append(
            (float(r["x0"]), float(r["y0"]), float(r["x1"]), float(r["y1"])))


def apply_masks(im, rects):
    if not rects:
        return im
    d = ImageDraw.Draw(im)
    w, h = im.size
    for x0, y0, x1, y1 in rects:
        box = (int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h))
        ring = []
        bx0, by0, bx1, by1 = box
        for yy in range(max(0, by0 - 6), min(h, by1 + 6)):
            for xx in (max(0, bx0 - 6), min(w - 1, bx1 + 5)):
                ring.append(im.getpixel((xx, yy)))
        for xx in range(max(0, bx0 - 6), min(w, bx1 + 6)):
            for yy in (max(0, by0 - 6), min(h - 1, by1 + 5)):
                ring.append(im.getpixel((xx, yy)))
        if ring:
            col = tuple(sorted(c[i] for c in ring)[len(ring) // 2] for i in range(3))
        else:
            col = (40, 40, 40)
        d.rectangle(box, fill=col)
    return im


PREP_AR = ("من", "في", "على", "عند", "مع", "إلى", "عن", "حتى", "بين")


def _balance(lines, f, maxw, d):
    """تقسيم أنضف: مفيش سطر بكلمة يتيمة، ومفيش سطر يبدأ بحرف جر (لو ينفع ننقل)."""
    lines = list(lines)
    for _ in range(6):
        changed = False
        for i in range(1, len(lines)):
            ws = lines[i].split()
            if not ws:
                continue
            starts_prep = ws[0] in PREP_AR or ws[0].startswith("لـ")
            if (len(ws) == 1 or starts_prep) and len(lines[i - 1].split()) > 1:
                cand_prev = lines[i - 1].split()
                moved = cand_prev[-1]
                new_prev = " ".join(cand_prev[:-1])
                new_cur = (moved + " " + lines[i]).strip()
                if (d.textlength(new_prev, font=f) <= maxw
                        and d.textlength(new_cur, font=f) <= maxw):
                    lines[i - 1] = new_prev
                    lines[i] = new_cur
                    changed = True
        if not changed:
            break
    return lines


def frame(base, photo, beat, t, gfrac, epname, tc=None):
    if tc is None:
        tc = t
    img = base.copy()
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, W, CAP_H], fill=BLACK)
    if CAPR is not None and WORDS:
        # كابشن كلمة-بكلمة جوّه الشريط الأسود فوق — الكابشن القديم مش بيترسم خالص
        for _ch in WORDS.values():
            if _ch and _ch[0]["t0"] <= STATE["t"] < _ch[-1]["t1"]:
                CAPR.draw(d, _ch, STATE["t"], W, H)
                break
    else:
        cap = beat["cap"]
        maxw = int(W * 0.86)
        size = 62
        lines = [cap]
        f = af(size)
        while size >= 34:
            f = af(size)
            words = cap.split()
            lines, cur = [], ""
            for wd in words:
                cand = (cur + " " + wd).strip()
                if d.textlength(cand, font=f) <= maxw:
                    cur = cand
                else:
                    if cur:
                        lines.append(cur)
                    cur = wd
            if cur:
                lines.append(cur)
            lines = _balance(lines, f, maxw, d)
            _hs = [d.textbbox((0, 0), l, font=f)[3] - d.textbbox((0, 0), l, font=f)[1] for l in lines]
            _sp = (max(_hs) * 1.06) if _hs else 0
            _vfit = (70 + _sp * (len(lines) - 1) + (_hs[-1] if _hs else 0)) <= (CAP_H - 14)
            _prep_ok = not any((l.split() and l.split()[0] in PREP_AR) for l in lines)
            if (len(lines) <= 3 and _vfit and _prep_ok
                    and all(d.textlength(l, font=f) <= maxw for l in lines)):
                break
            size -= 2
        y = 70
        _hs2 = [d.textbbox((0, 0), l, font=f)[3] - d.textbbox((0, 0), l, font=f)[1] for l in lines]
        _step = int(max(_hs2) * 1.06) if _hs2 else int(size * 1.34)
        for ln in lines:
            d.text((W // 2, y), ln, font=f, fill=WHITE, anchor="ma")
            if len(BOXES) < 4000:
                try:
                    BOXES.append({"gid": beat.get("gid") or ("L%s" % beat.get("line")),
                                  "kind": "cap", "text": ln, "size": size,
                                  "box": [round(v, 1) for v in d.textbbox((W // 2, y), ln, font=f, anchor="ma")]})
                except Exception:
                    pass
            y += _step   # المسافة من ارتفاع السطر نفسه — الرقم الثابت كان بيخلّي السطور تتراكب
        if beat.get("sub"):
            d.text((W // 2, y + 14), beat["sub"], font=af(38), fill=GREY, anchor="ma")
        d.rectangle([0, CAP_H - 4, W, CAP_H], fill=GOLD + (128,))
    d.rectangle([IMG_X, IMG_Y, IMG_X + IMG_W, IMG_Y + IMG_H],
                outline=GOLD + (89,), width=2)
    # سقف الزووم ١٫٣٠× (قاعدة check_zoom): اللقطة الطويلة بتزوّم أبطأ بدل ما تعدّي السقف
    _span = MAX_ZOOM_FIG if isinstance(photo, Image.Image) else MAX_ZOOM_SPAN
    _rate = min(ZOOM_PER_FRAME * FPS, _span / max(1e-6, float(beat.get("len") or 1.0)))
    _abs = STATE.get("t", 0.0)
    if _abs < 3.0:
        # هوك: أول ٣ ث لازم تتحرك — زووم متدرّج بيقفز كل ثانية بدل الزووم الناعم.
        # (check_hook_visual: ٣ أحداث بصرية على الأقل في أول ٣ ث)
        # نبضة كل نص ثانية (تطلع وتنزل) — الحركة بتتشاف، والزووم بيرجع لمكانه عند ٣ ث
        z = 1.0 + _rate * _abs + 0.09 * (int(_abs * 2) % 2)
    else:
        z = 1.0 + _rate * tc
    if photo is not None:
        bw, bh = photo.size
        ww, hh = bw / z, bh / z
        box = ((bw - ww) / 2, (bh - hh) / 2, (bw + ww) / 2, (bh + hh) / 2)
        p = photo.transform((IMG_W, IMG_H), Image.EXTENT, box, resample=Image.BILINEAR)
        img.paste(p, (IMG_X, IMG_Y))
        rnd = random.Random(int(tc * 1000) + 7919)
        nd = ImageDraw.Draw(img, "RGBA")
        for _ in range(900):
            dx = IMG_X + rnd.randrange(0, IMG_W - 2)
            dy = IMG_Y + rnd.randrange(0, IMG_H - 2)
            c = (255, 255, 255, 34) if rnd.random() > 0.5 else (0, 0, 0, 34)
            nd.rectangle([dx, dy, dx + 1, dy + 1], fill=c)
    for i in range(3):
        if tc < SHOW_AT[i]:
            continue
        lab = beat.get("l%d" % (i + 1)) or ""
        mx, my = beat.get("x%d" % (i + 1)), beat.get("y%d" % (i + 1))
        has_mark = mx not in (None, "") and my not in (None, "")
        # تسمية l1/l2/l3 اتشالت: الكابشن فوق بيقول الجملة كاملة، والتسمية تحته تكرار.
        # العلامة المرقّمة (marker) لسه بتترسم لو فيه إحداثيات.
        _ = lab
        if has_mark:
            px = IMG_X + int(float(mx) * IMG_W)
            py = IMG_Y + int(float(my) * IMG_H)
            m = 22
            d.rectangle([px - m, py - m, px + m, py + m], fill=(0, 0, 0, 230))
            d.text((px, py), str(i + 1), font=af(32), fill=GOLD, anchor="mm")
    d.text((W - 40, 1862), "GERMAN CARS EGYPT", font=lf(24), fill=FOOT, anchor="rm")
    d.rectangle([0, 1900, W, 1908], fill=BAR)
    d.rectangle([0, 1900, int(60 + 960 * gfrac), 1908], fill=GOLD)
    return img


OPENING = None      # {"secs":3.0,"beats":[{"img":..,"word":..,"t0":..,"t1":..}]}
BOXES = []          # صناديق نص الكابشن — بتتكتب في text_boxes.json بعد الرندر


def opening_frame(base, photo, word, t, gfrac, tc):
    """افتتاحية: صورة كاملة + كلمة كبيرة بتضرب في الشريط. القطع والكلمة بيتغيّروا كل ثانية."""
    img = base.copy()
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, W, CAP_H], fill=BLACK)
    if photo is not None:
        bw, bh = photo.size
        z = 1.0 + min(ZOOM_PER_FRAME * FPS, 0.10 / max(1e-6, 1.0)) * tc
        ww, hh = bw / z, bh / z
        box = ((bw - ww) / 2, (bh - hh) / 2, (bw + ww) / 2, (bh + hh) / 2)
        _H = 1380      # الافتتاحية بتملأ الكادر لحد الفوتر
        img.paste(photo.transform((IMG_W, _H), Image.EXTENT, box, resample=Image.BILINEAR),
                  (IMG_X, IMG_Y))
    d.rectangle([IMG_X, IMG_Y, IMG_X + IMG_W, IMG_Y + 1380], outline=GOLD + (89,), width=2)
    size = 116
    f = af(size)
    while size > 54 and d.textlength(word, font=f) > W * 0.90:
        size -= 6
        f = af(size)
    d.text((W // 2, CAP_H // 2), word, font=f, fill=WHITE, anchor="mm")
    d.rectangle([0, CAP_H - 4, W, CAP_H], fill=GOLD + (128,))
    d.text((W - 40, 1862), "GERMAN CARS EGYPT", font=lf(24), fill=FOOT, anchor="rm")
    d.rectangle([0, 1900, W, 1908], fill=BAR)
    d.rectangle([0, 1900, int(60 + 960 * gfrac), 1908], fill=GOLD)
    return img


def run(args):
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + args, check=True)


def dur(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", p], capture_output=True, text=True)
    return float(out.stdout.strip())


def video_frames(path):
    import hashlib
    import glob as _g
    # المفتاح لازم يشمل mtime والحجم: غير كده إعادة توليد الـfig مش بتلغي الكاش،
    # والرندر بياخد فريمات قديمة وانت فاكر إنك رندرت النسخة الجديدة (حصل في s107).
    try:
        _st = os.stat(path)
        _sig = "%s|%d|%d" % (path, int(_st.st_mtime), _st.st_size)
    except OSError:
        _sig = path
    key = hashlib.md5(_sig.encode("utf-8")).hexdigest()[:10]
    d = "/tmp/sframes_" + key
    if not _g.glob(d + "/*.png"):
        os.makedirs(d, exist_ok=True)
        run(["-i", path, "-vf", "fps=%d" % FPS, os.path.join(d, "f%04d.png")])
    return {"files": sorted(_g.glob(d + "/*.png"))}


def card_frame_gate(ep):
    """بوابة ثابتة قبل أي رندر: أي نص بيعدّي حدود إطار الكارت = وقف."""
    man = os.path.join(ep, "card_frames.json")
    if not os.path.exists(man):
        return
    gate = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gates", "check_card_frames.py")
    rc = subprocess.call([sys.executable, gate, man])
    if rc != 0:
        raise SystemExit("بوابة إطار الكارت رفضت — مفيش رندر")


def has_audio(path):
    """الفيديو فيه مسار صوت فعلًا؟ ffprobe هو الحكم، مش حجم الملف."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a",
                        "-show_entries", "stream=index", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return bool((r.stdout or "").strip())


def main():
    global CAPR, WORDS
    ep = sys.argv[1].rstrip("/")
    if "--words" in sys.argv:
        import sys as _s
        _wp = _s.argv[_s.argv.index("--words") + 1]
        _here = os.path.dirname(os.path.abspath(__file__))
        _s.path.insert(0, os.path.join(_here, "cw"))
        from caption_words import CaptionRenderer, load_words  # noqa: E402
        WORDS = load_words(_wp)
        # الشريط الأسود فوق ٠–٤٠٠px من ١٩٢٠ → النطاق ٦٪–١٨٫٥٪
        _cs = int(_s.argv[_s.argv.index("--cap-size") + 1]) if "--cap-size" in _s.argv else 96
        CAPR = CaptionRenderer(os.path.join(_here, "fonts", "Cairo-Bold.ttf"),
                               size=_cs, floor=_cs, band=(0.06, 0.185))
        print("كابشن كلمة-بكلمة: %d سطر كابشن من %s" % (len(WORDS), _wp))
    name = os.path.basename(ep)
    tmp = "/workspace/gce/tmp_vs_%s" % name   # مش /tmp — بيتفضّى بين النداءات
    if os.path.exists(os.path.join(tmp, ".done")):
        if not os.environ.get("GCE_PART") and os.environ.get("GCE_MUX") != "1":
            # ممنوع نمسح الأجزاء وإحنا في وضع الدمج — ده كان بيمسحها قبل ما يلمّها
            shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)

    card_frame_gate(ep)
    global OPENING
    _op = os.path.join(ep, "opening.json")
    if os.path.exists(_op):
        OPENING = json.load(open(_op, encoding="utf-8"))
        print("افتتاحية: %d ضربة في %.1f ث" % (len(OPENING["beats"]), OPENING.get("secs", 3.0)))
    load_masks(os.path.join(ep, "masks.csv"))
    beats = list(csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")))
    if not beats:
        raise SystemExit("beats.csv فاضي")
    for b in beats:
        b["dur_s"] = float(b["dur_s"])
    # سطر ممكن يعرض أكتر من عنصر (صورة + كارت). العمود `extra` = مسارات مفصولة بـ`;`
    # المدة تتقسم بالتساوي على العناصر، والمجموع ما بيتغيّرش — فالسطر اللي عنده عنصر
    # واحد بيتعرض زي ما هو بالحرف (قرار الأب ٣٠/١٢).
    _expanded = []
    for b in beats:
        _ex = [x.strip() for x in (b.get("extra") or "").split(";") if x.strip()]
        if not _ex:
            _expanded.append(b)
            continue
        _n = 1 + len(_ex)
        # كل عنصر بياخد فاصل بعده، فالعناصر الزيادة بتضيف فواصل ما كانتش موجودة.
        # المدة المتاحة = مدة السطر ناقص الفواصل الزيادة، وتتقسم بالتساوي.
        _g = float(b.get("gap_after") or GAP)
        _each = (b["dur_s"] - _g * len(_ex)) / _n
        _first = dict(b); _first["dur_s"] = _each
        _expanded.append(_first)
        for _k, _p in enumerate(_ex):
            _c = dict(b)
            _c["dur_s"] = _each
            _c["img"] = _p
            _c["gid"] = "%s%s" % (b.get("gid") or ("L%s" % b["line"]), "abcdefgh"[_k + 1])
            _c["cap"] = ""          # الكابشن مرة واحدة على أول عنصر
            _c.pop("extra", None)
            _expanded.append(_c)
    beats = _expanded
    for i, b in enumerate(beats):
        _g = float(b.get("gap_after") or GAP)   # فاصل لكل سطر — الخطاف بيستخدم 0.35
        b["len"] = b["dur_s"] + (TAIL if i == len(beats) - 1 else _g) + (LEAD if i == 0 else 0.0)
    # خط زمني واحد: حدود كل لقطة بالثانية، وعدد فريماتها = فرق حدّيها.
    # تقريب كل لقطة لوحدها كان بيتراكم على ٤١ لقطة → انحراف عن الصوت (٠٫١٨ ث).
    bounds, _t = [], 0.0
    for b in beats:
        bounds.append((_t, _t + b["len"]))
        _t += b["len"]
    total = _t
    # الافتتاحية بتتزاد قبل المحتوى، مش بتاكل منه: نزحزح كل الحدود بمدة الافتتاحية.
    _intro = float(OPENING.get("secs") or 3.0) if OPENING else 0.0
    if _intro > 0:
        bounds = [(a + _intro, b + _intro) for a, b in bounds]
        total = bounds[-1][1]

    cstart = {}
    _acc = 0.0
    for b in beats:
        gid = b.get("gid") or ("L%s" % b["line"])
        cstart.setdefault(gid, _acc)
        _acc += b["len"]

    base = background()
    photos = {}
    for b in beats:
        p = b.get("img") or ""
        if p and p not in photos:
            if p.lower().endswith((".mp4", ".mov", ".webm")):
                photos[p] = video_frames(p)
            else:
                photos[p] = fit(apply_masks(Image.open(p).convert("RGB"), MASKS.get(p)),
                                IMG_W * 2, IMG_H * 2)
    # صور الافتتاحية: لازم تتحمّل حتى لو مش في beats.csv — من غيرها الضربة بتقع
    # على صورة الضربة اللي قبلها والفريم بيفضل ساكن (اتشافت في s99: حدث واحد في ٣ ث).
    if OPENING:
        for _o in OPENING.get("beats") or []:
            _ip = _o.get("img") or ""
            if _ip and _ip not in photos and os.path.exists(_ip):
                photos[_ip] = fit(apply_masks(Image.open(_ip).convert("RGB"), MASKS.get(_ip)),
                                  IMG_W * 2, IMG_H * 2)

    vid = os.path.join(tmp, "video.mp4")
    part = os.environ.get("GCE_PART", "")
    if os.environ.get("GCE_MUX") == "1":
        import glob as _g
        parts = sorted(_g.glob(os.path.join(tmp, "part_*.mp4")))
        if not parts:
            raise SystemExit("مفيش أجزاء")
        lst = os.path.join(tmp, "plist.txt")
        with open(lst, "w") as f:
            for p in parts:
                f.write("file '%s'\n" % p)
        run(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", vid])
    else:
        if part:
            idx, tot = [int(x) for x in part.split("/")]
            per = (len(beats) + tot - 1) // tot
            sl = beats[idx * per:(idx + 1) * per]
            outv = os.path.join(tmp, "part_%02d.mp4" % idx)
        else:
            sl = beats
            outv = vid
        idx0 = beats.index(sl[0]) if sl else 0
        done_len = bounds[idx0][0] if sl else 0.0
        enc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-",
             "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
             "-pix_fmt", "yuv420p", outv], stdin=subprocess.PIPE)
        elapsed = done_len
        if _intro > 0 and idx0 == 0:
            _nf = int(round(_intro * FPS))
            for _fi in range(_nf):
                _ot = _fi / FPS
                ob = None
                for _o in OPENING["beats"]:
                    if float(_o["t0"]) <= _ot < float(_o["t1"]):
                        ob = _o
                        break
                if ob is None:
                    ob = OPENING["beats"][-1]
                _ph = photos.get(ob["img"])
                if isinstance(_ph, dict):
                    _fs = _ph["files"]
                    _ph = fit(Image.open(_fs[min(_fi, len(_fs) - 1)]).convert("RGB"),
                              IMG_W * 2, IMG_H * 2)
                if _ph is None:
                    continue
                g = _ot / total
                fr = opening_frame(base, _ph, ob["word"], _ot, g, _ot)
                enc.stdin.write(fr.tobytes())
        for j, b in enumerate(sl):
            gi = idx0 + j
            f0 = int(round(bounds[gi][0] * FPS))
            f1 = int(round(bounds[gi][1] * FPS))
            n = max(1, f1 - f0)
            ph = photos.get(b.get("img") or "")
            seq = ph if isinstance(ph, dict) else None
            if seq:
                ph = None
            for k in range(n):
                if seq:
                    fk = seq["files"][min(k, len(seq["files"]) - 1)]
                    ph = fit(Image.open(fk).convert("RGB"), IMG_W * 2, IMG_H * 2)
                g = (elapsed + k / FPS) / total
                gid = b.get("gid") or ("L%s" % b["line"])
                tc = elapsed - cstart.get(gid, elapsed) + k / FPS
                STATE["t"] = elapsed + k / FPS
                enc.stdin.write(frame(base, ph, b, k / FPS, g, name, tc).tobytes())
            elapsed = bounds[gi][1]
        enc.stdin.close()
        enc.wait()
        if enc.returncode:
            raise SystemExit("ffmpeg فشل")
        print("part", outv, round(dur(outv), 2), flush=True)
    if BOXES and part and os.environ.get("GCE_MUX") != "1":
        # كل جزء بيكتب صناديقه لوحده — الدمج بيجمعهم
        import glob as _gg
        with open("/tmp/tb_%s_%s.json" % (name, part.replace("/", "_")), "w", encoding="utf-8") as _fh:
            json.dump(BOXES, _fh, ensure_ascii=False)
        if part:
            return
    print("video", round(dur(vid), 2), flush=True)
    # صناديق النص: تتكتب مرة واحدة بعد الرندر (أو الدمج) — منها بتشتغل check_wrap وcheck_text_overlap
    if (not part or os.environ.get("GCE_MUX") == "1"):
        _seen, _cards = set(), []
        _all = list(BOXES)
        import glob as _gg
        # الدمج بيلف على أجزاء الرندر. لو أي جزء ما كتبش صناديقه، الملف النهائي بيطلع
        # ناقص والباقي بيعدّي — فسكوت هنا = تغطية وهمية. عدد الأجزاء لازم يطابق المتوقع.
        _want = int(os.environ.get("GCE_PARTS", "0") or 0)
        _got = sorted(_gg.glob("/tmp/tb_%s_*.json" % name))
        if _want and len(_got) != _want:
            raise SystemExit("صناديق النص ناقصة: %d ملف جزء من %d — الدمج مرفوض"
                             % (len(_got), _want))
        for _f in _got:
            try:
                _all += json.load(open(_f, encoding="utf-8"))
            except Exception:
                pass
        for _b in _all:
            _k = (_b["gid"], _b["text"])
            if _k in _seen:
                continue
            _seen.add(_k)
            _cards.append(_b)
        _tb = os.path.join("/workspace/gce/fline/assets", name)
        os.makedirs(_tb, exist_ok=True)
        with open(os.path.join(_tb, "text_boxes.json"), "w", encoding="utf-8") as _fh:
            json.dump({"w": W, "h": H, "cards": _cards}, _fh, ensure_ascii=False, indent=1)
        print("text_boxes.json: %d سطر كابشن" % len(_cards))

    out = os.path.join(os.environ.get("GCE_OUT", "/workspace/gce"), "%s_short.mp4" % name)
    run(["-i", vid, "-c", "copy", out])
    # مخرج ساكت = مرفوض، مش تحذير. الملف اللي بيطلع بلا مسار صوت بيعدّي كل فحص
    # شكلي (مدته صح، مقاسه صح، حجمه أكبر من صفر) وهو مش فيديو يتنشر. بيتحوّل
    # لـ`.SILENT_REJECTED` عشان محدش ياخده بالغلط، والرندر بيفشل.
    if not has_audio(out):
        bad = out + ".SILENT_REJECTED"
        try:
            os.replace(out, bad)
        except OSError:
            pass
        print("FAIL: المخرج بلا مسار صوت — اتحوّل لـ%s" % bad, flush=True)
        raise SystemExit(3)
    open(os.path.join(tmp, ".done"), "w").close()
    print("out", round(dur(out), 2), out, flush=True)


if __name__ == "__main__":
    main()
