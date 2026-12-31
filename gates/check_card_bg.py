# -*- coding: utf-8 -*-
"""check_card_bg — كل كارت لازم يقف على حاجة بصرية، والقياس بالتباين مش بالعين.

كارت نص على خلفية فاضية = الفيديو بيبان رخيص. الخلفية «موجودة» لما منطقة بره
بانل النص يكون فيها تباين: انحراف معياري للسطوع فوق الحد. صورة مغسولة لدرجة
إنها بقت بيضا بتفشل هنا زي الكارت الفاضي بالظبط — وده المقصود.

    python3 gates/check_card_bg.py <ep> [--min-std 12]
"""
import csv
import json
import os
import sys

from PIL import Image, ImageStat

# المسار من البيئة: البوابة بقت جوّه الريبو، ومسار البوكس مش موجود هنا.
ROOT = os.environ.get("GCE_ROOT") or "/workspace/gce"
# المقاسين المعروفين: كارت v6 (1920×1080) وكارت مقصوص (1200×1050). أي مقاس تاني
# = تخطيط مش معروف → «مش قادر أقيس» (٢)، مش FAIL على كارت سليم (RULES 71).
KNOWN_SIZES = ((1920, 1080), (1200, 1050))
# حدود البانل بعد قص الكارت (1200×1050) — المنطقة بره البانل هي اللي بتتحكم
PANEL = (175, 240, 1025, 810)   # بانل الرسم في إحداثيات الكارت بعد القص
MIN_STD = 12.0


# تخطيط v6 (١٩٢٠×١٠٨٠): مفيش «بانل» — النص على عمود شمال والصورة في نافذة يمين.
# المقياس المكافئ: تباين نافذة الصورة نفسها. لو الصورة مغسولة/فاضية الرقم بيقع.
V6_IMG = (822, 141, 1872, 1062)


def v6_std(im):
    g = im.convert("L")
    px = g.load()
    x0, y0, x1, y1 = V6_IMG
    vals = []
    for y in range(y0, min(y1, im.size[1]), max(1, (y1 - y0) // 100)):
        for x in range(x0, min(x1, im.size[0]), max(1, (x1 - x0) // 100)):
            vals.append(px[x, y])
    if not vals:
        return 0.0
    m = sum(vals) / float(len(vals))
    return (sum((v - m) ** 2 for v in vals) / float(len(vals))) ** 0.5


def outside_std(im):
    w, h = im.size
    g = im.convert("L")
    px = g.load()
    vals = []
    step = max(1, w // 120)
    for y in range(0, h, max(1, h // 120)):
        for x in range(0, w, step):
            if PANEL[0] <= x <= PANEL[2] and PANEL[1] <= y <= PANEL[3]:
                continue
            vals.append(px[x, y])
    if not vals:
        return 0.0
    m = sum(vals) / float(len(vals))
    var = sum((v - m) ** 2 for v in vals) / float(len(vals))
    return var ** 0.5


def video_frames(video, times, workdir):
    """فريم لكل توقيت من الفيديو — عشان البوابة تتشغّل على اللي اتنشر فعلاً.

    الكارت الفاضي اللي بيبان في الفيديو مش لازم يكون له PNG على الديسك: الفيديو
    نفسه هو الدليل. الاستخراج بـffmpeg، والقياس بنفس دالة الصور.
    """
    import subprocess
    import tempfile
    out = []
    for t in times:
        p = os.path.join(workdir, "t%.2f.png" % t)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", video,
                            "-frames:v", "1", p], capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(p):
            raise RuntimeError("مش قادر أستخرج فريم عند %.2f ث: %s" % (t, (r.stderr or "")[-200:]))
        out.append(("%s@%.1fs" % (os.path.basename(video), t), p))
    return out


def main():
    a = sys.argv[1:]
    ep = a[0].rstrip("/")
    mn = float(a[a.index("--min-std") + 1]) if "--min-std" in a else MIN_STD
    name = os.path.basename(ep)
    # وضع الفيديو: <video> --at 24,30,36  → بيقيس الفريمات دي من الفيديو نفسه.
    if "--at" in a:
        video = ep
        times = [float(x) for x in a[a.index("--at") + 1].split(",") if x.strip()]
        if not times:
            print("MISSING_INPUT: --at فاضي — مفيش توقيتات أقيسها")
            return 2
        import tempfile
        work = tempfile.mkdtemp(prefix="bgvid_")
        try:
            pairs = video_frames(video, times, work)
        except RuntimeError as e:
            print("MISSING_INPUT: %s" % e)
            return 2
        bad = []
        for label, path in pairs:
            im = Image.open(path)
            if im.size not in KNOWN_SIZES:
                print("MISSING_INPUT: %s مقاسه %dx%d — مش تخطيط كارت معروف"
                      % (label, im.size[0], im.size[1]))
                return 2
            v = v6_std(im) if im.size == (1920, 1080) else outside_std(im)
            print("  %-28s تباين %.1f" % (label, v))
            if v < mn:
                bad.append((label, v))
        print("== خلفية الكارت من الفيديو: %s — %d فريم · الحد %.1f"
              % (os.path.basename(video), len(pairs), mn))
        if bad:
            print("FAIL: %d فريم على خلفية فاضية (%s)"
                  % (len(bad), " · ".join("%s=%.1f" % b for b in bad)))
            return 3
        print("PASS: كل الفريمات وراها حاجة بصرية")
        return 0
    ct = os.path.join(ep, "card_texts.csv")
    if not os.path.exists(ct):
        # N/A مشروع بس لو المانيفست سمّى الكروت وقال إنها رسومات (مفيش صور تتحاسب).
        _cfj = os.path.join(ep, "card_frames.json")
        if os.path.exists(_cfj):
            try:
                _cards = (json.load(open(_cfj, encoding="utf-8")) or {}).get("cards") or {}
            except Exception:
                _cards = {}
            _named = [k for k, v in _cards.items() if (v or {}).get("photo") is False]
            if _cards and len(_named) == len(_cards):
                print("PASS — N/A: %d كارت كلهم رسومات مرسومة بكودنا، مفيش خلفية صور تتحاسب" % len(_cards))
                return 0
        print("FAIL: مفيش card_texts.csv — صفر كارت مش PASS")
        return 3
    gids = [r["gid"].strip() for r in csv.DictReader(open(ct, encoding="utf-8-sig")) if (r.get("gid") or "").strip()]
    if not gids:
        print("FAIL: card_texts.csv فاضي — صفر كارت مش PASS")
        return 3
    base = os.path.join(ROOT, "fline", "assets", name)
    bad, rows, miss = [], [], []
    for g in gids:
        p = os.path.join(base, g + ".png")
        if not os.path.exists(p):
            miss.append(g)
            continue
        _im = Image.open(p)
        if _im.size not in KNOWN_SIZES:
            print("MISSING_INPUT: %s مقاسه %dx%d — مش تخطيط كارت معروف (%s). "
                  "مش هقيسه بمقاس تاني." % (g, _im.size[0], _im.size[1],
                                           " · ".join("%dx%d" % k for k in KNOWN_SIZES)))
            return 2
        s = v6_std(_im) if _im.size == (1920, 1080) else outside_std(_im)
        rows.append((g, s))
        if s < mn:
            bad.append((g, s))
    if miss:
        # N/A مشروع: مفيش فريمات كروت مرندرة أصلاً، والمانيفست بيقول كلها رسومات.
        _cfj = os.path.join(ep, "card_frames.json")
        if os.path.exists(_cfj):
            try:
                _cards = (json.load(open(_cfj, encoding="utf-8")) or {}).get("cards") or {}
            except Exception:
                _cards = {}
            if _cards and all((v or {}).get("photo") is False for v in _cards.values()):
                print("PASS — N/A: %d كارت كلهم رسومات مرسومة بكودنا، مفيش فريمات كروت صور تتحاسب" % len(_cards))
                return 0
        print("MISSING_INPUT: %d كارت مفيش له صورة (%s) — الصور مش موجودة على الديسك"
              % (len(miss), ", ".join(miss[:6])))
        return 2
    if not rows:
        print("FAIL: صفر كارت مفحوص — مش PASS")
        return 3
    lo = min(rows, key=lambda r: r[1])
    print("== خلفية الكارت: %s — %d كارت · أقل تباين %.1f (%s) · الحد %.1f"
          % (name, len(rows), lo[1], lo[0], mn))
    for g, s in bad:
        print("  FAIL %s — تباين الخلفية %.1f — خلفية فاضية فعليًا" % (g, s))
    if bad:
        print("FAIL: %d كارت واقف على خلفية فاضية" % len(bad))
        return 3
    print("PASS: كل كارت وراه حاجة بصرية")
    return 0


if __name__ == "__main__":
    sys.exit(main())
