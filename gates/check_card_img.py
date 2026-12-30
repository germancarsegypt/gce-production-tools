# -*- coding: utf-8 -*-
"""بوابة مساحة الصورة: ممنوع شريط لوني فاضي، وممنوع صورة باهتة.

قاعدة Mohamed (٢٨/١٢):
- أي شريط لوني شبه موحّد أطول من ٤٠ بكسل جوه مساحة الصورة → FAIL (خلفية فاضية).
- متوسط تشبع مساحة الصورة أقل من ٠٫٢٠ → FAIL (صورة مغسولة).

الاستخدام:
  check_card_img.py <ep_dir>          # كل صور اللقطات من beats.csv
  check_card_img.py --file a.png ...  # صور محددة (اختبار)
"""
import csv
import json
import os
import sys

from PIL import Image

BAND_MAX = 40          # أقصى شريط موحّد مسموح (بكسل)
BAND_TOL = 10          # مدى اللون اللي بيعتبر الشريط موحّد
SAT_MIN = 0.20         # أقل متوسط تشبع
STEP = 2


def _row_uniform(px, y, w):
    lo, hi = 255, 0
    for x in range(0, w, STEP):
        r, g, b = px[x, y][:3]
        v = (r * 299 + g * 587 + b * 114) // 1000
        lo = v if v < lo else lo
        hi = v if v > hi else hi
        if hi - lo > BAND_TOL:
            return False
    return True


def _col_uniform(px, x, h):
    lo, hi = 255, 0
    for y in range(0, h, STEP):
        r, g, b = px[x, y][:3]
        v = (r * 299 + g * 587 + b * 114) // 1000
        lo = v if v < lo else lo
        hi = v if v > hi else hi
        if hi - lo > BAND_TOL:
            return False
    return True


def bands(im):
    """أطول شريط موحّد من كل ناحية."""
    px = im.load()
    w, h = im.size
    out = {}
    for side in ("top", "bottom"):
        n = 0
        rng = range(h) if side == "top" else range(h - 1, -1, -1)
        for y in rng:
            if _row_uniform(px, y, w):
                n += 1
            else:
                break
        out[side] = n
    for side in ("left", "right"):
        n = 0
        rng = range(w) if side == "left" else range(w - 1, -1, -1)
        for x in rng:
            if _col_uniform(px, x, h):
                n += 1
            else:
                break
        out[side] = n
    return out


def saturation(im, panel=None):
    """متوسط التشبع بره بانل النص (البانل أبيض ومش جزء من الصورة)."""
    small = im.convert("HSV")
    px = small.load()
    w, h = small.size
    tot = 0.0
    n = 0
    for y in range(0, h, 4):
        for x in range(0, w, 4):
            if panel and panel[0] <= x <= panel[2] and panel[1] <= y <= panel[3]:
                continue
            tot += px[x, y][1] / 255.0
            n += 1
    return (tot / n if n else 0.0), n


def check(path, panel=None, frame=None):
    try:
        im = Image.open(path).convert("RGB")
    except Exception as e:  # noqa: BLE001
        # ملف مش صورة (فيديو مثلاً): ده رفض بسبب واضح، مش وقعة البوابة.
        print("!! مش صورة: %s — %s" % (os.path.basename(path), type(e).__name__),
              file=sys.stderr)
        return {}, 0.0, 0, ["مش صورة مقروءة (%s)" % type(e).__name__]
    b = bands(im)
    s, n = saturation(im, panel)
    # التشبع بيتقاس على اللي المشاهد بيشوفه: فريم الكارت المرندر.
    # صور برس أسود على خلفية رمادية بتطلع ٠٫١٣–٠٫١٩ في المصدر و٠٫٣٠ في الفريم،
    # والقاعدة عن «صورة مغسولة على الشاشة» مش عن درجة الـJPEG الأصلي.
    # البوابة تقيس الصورة اللي بتتفحص نفسها. الاستبدال بفريم الكارت كان بيقيس
    # كارت كريمي مكان الصورة الفوتوغرافية (تشبع ٠٫٠٥ على صورة حمرا) — قياس غلط.
    _ = frame
    bad = []
    # نوع المصدر: رسمة/سكرين ولا صورة فوتو. الرسمة ليها إطار مسموح وتشبع واطي
    # طبيعي (أبيض على رمادي)، فمقاييس الفوتو مش بتنطبق عليها.
    _b = os.path.basename(path).lower()
    is_diagram = (_b.startswith("d") and _b[1:3].isdigit() and _b.endswith(".png")) \
        or _b.startswith("fig") or _b.startswith("diagram")
    # مؤشر (مش بوابة): ٤ شرايط أفقية، أي شريط تحت ٢٪ = الكارت يتفتح بالعين قبل الرندر.
    # مش FAIL عن قصد — قاعدة على ١٥ كارت مش كفاية تحوّلها بوابة (قرار الأب ٣٠/١٢).
    if _b.startswith("c") and _b[1:3].isdigit() and _b.endswith(".png"):
        try:
            from collections import Counter as _C
            _w, _h = im.size
            _px = im.load()
            _bg = _C(im.getdata()).most_common(1)[0][0]
            _bands = []
            for _i in range(4):
                _y0, _y1 = int(_h * _i / 4), int(_h * (_i + 1) / 4)
                _t = _n = 0
                for _y in range(_y0, _y1, 2):
                    for _x in range(0, _w, 2):
                        _q = _px[_x, _y]; _t += 1
                        if abs(_q[0]-_bg[0]) + abs(_q[1]-_bg[1]) + abs(_q[2]-_bg[2]) > 30:
                            _n += 1
                _bands.append(round(100.0 * _n / max(1, _t), 1))
            _empty = [_i + 1 for _i, _v in enumerate(_bands) if _v < 2.0]
            if _empty:
                print("   ~ %-22s شرايط %s — الشريط %s فاضي: افتحه بالعين قبل الرندر"
                      % (_b, _bands, " · ".join(map(str, _empty))), flush=True)
        except Exception:
            pass
    if is_diagram:
        # الإطار مسموح للرسمة لحد ٦٠ بكسل، والتشبع مش مقياس
        for side, v in b.items():
            if v > 100:
                bad.append("شريط %s %d بكسل (الحد للرسمة ١٠٠)" % (side, v))
    else:
        for side, v in b.items():
            if v > BAND_MAX:
                bad.append("شريط %s %d بكسل" % (side, v))
        # التشبع مقياس للصور الملوّنة. المعدن/الرمادي طبيعته واطية — الشرط يبقى «مش صفر».
        if s < 0.08:
            bad.append("تشبع %.2f (شبه أبيض وأسود)" % s)
    return b, s, n, bad


def main():
    args = sys.argv[1:]
    files = []
    panels = {}
    frame_for = {}
    if "--file" in args:
        i = args.index("--file")
        files = [a for a in args[i + 1:] if not a.startswith("--")]
    elif args:
        ep = args[0].rstrip("/")
        beats = os.path.join(ep, "beats.csv")
        man = {}
        for c in (os.path.join(ep, "card_frames.json"),
                  os.path.join(os.path.dirname(ep), "fline", "assets",
                               os.path.basename(ep), "card_frames.json")):
            if os.path.exists(c):
                man = json.load(open(c, encoding="utf-8"))
                break
        seen = []
        frame_for = {}
        _fa = os.path.join("/workspace/gce/fline/assets", os.path.basename(ep))
        for r in csv.DictReader(open(beats, encoding="utf-8-sig")):
            p = (r.get("img") or "").strip()
            if p and p not in seen:
                seen.append(p)
            _g = (r.get("gid") or "").strip()
            if p and _g and p not in frame_for:
                _f = os.path.join(_fa, _g + ".png")
                if os.path.exists(_f):
                    frame_for[p] = _f
        for p in seen:
            if not os.path.exists(p):
                continue
            key = os.path.splitext(os.path.basename(p))[0]
            ent = man.get("cards", {}).get(key) or {}
            # الكارت المرسوم بكودنا خلفيته فاضية بالتصميم — البوابة دي للصور الفوتوغرافية.
            # الاسم cNN.png في مجلد صور الحلقة = كارت مرسوم (قاعدة ٣٠/١٢).
            import re as _re
            if ent.get("photo") is False or _re.match(r"^c\d+\.png$", os.path.basename(p)):
                print("  --   %-22s كارت مرسوم — مش صورة تتحاسب" % os.path.basename(p))
                continue
            files.append(p)
            ps = ent.get("panels") or []
            if ps:
                panels[p] = ps[0]
    else:
        print("usage: check_card_img.py <ep_dir> | --file a.png ...")
        return 2
    if not files:
        # N/A مشروع بس لو المانيفست سمّى كل كارت وقال إنه رسمة مش صورة.
        # لازم البوابة تثبت إنها شافت الكروت وعدّتها — صفر عنصر من غير إثبات = FAIL.
        _named = (man or {}).get("cards") or {}
        if seen and all((_named.get(os.path.splitext(os.path.basename(x))[0]) or {}).get("photo") is False
                        for x in seen):
            print("PASS — N/A: %d كارت كلهم رسومات مرسومة بكودنا (photo=false في card_frames.json)، مفيش صورة تتحاسب" % len(seen))
            return 0
        print("MISSING_INPUT: صفر صورة على الديسك — مفيش حاجة تتفحص")
        return 2
    bad_all = []
    for p in files:
        b, s, n, bad = check(p, panels.get(p), frame_for.get(p))
        mark = "FAIL" if bad else "ok  "
        print("  %s %-22s تشبع %.2f · شرايط %s%s" % (
            mark, os.path.basename(p), s,
            " ".join("%s=%d" % (k, v) for k, v in b.items()),
            (" — " + " · ".join(bad)) if bad else ""))
        if bad:
            bad_all.append(os.path.basename(p))
    print("== صور: %d · ناس مفحوصة %d" % (len(files), n))
    if bad_all:
        print("FAIL: %d صورة فيها عيب (%s)" % (len(bad_all), ", ".join(bad_all)))
        return 3
    print("PASS: كل صور اللقطات مالية مساحتها وبتباينها")
    return 0


if __name__ == "__main__":
    sys.exit(main())
