# -*- coding: utf-8 -*-
"""dump_frames — فريمات PNG بالحجم الكامل من نفس كود الرندرر (بدون ffmpeg).

  python3 tools/dump_frames.py queue_v6/s108 --out /tmp/frames --cards 4 --openings 2

بيستخدم render_v6 نفسه: background() · photos · frame() · opening_plate().
مفيش إعادة كتابة لرسم — الفريم اللي بيتحفظ هو اللي الماستر بيرسمه.
"""
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import render_v6 as R  # noqa: E402
from PIL import Image  # noqa: E402


def load(ep):
    beats = list(csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")))
    dmap = {}
    dp = os.path.join(ep, "vo", "durations.csv")
    if os.path.exists(dp):
        rows = list(csv.DictReader(open(dp, encoding="utf-8-sig")))
        col = "dur_s" if "dur_s" in rows[0] else "duration_s"
        dmap = {int(r["line"]): float(r[col]) for r in rows}
    for b in beats:
        if not (b.get("dur_s") or "").strip():
            b["dur_s"] = str(dmap.get(int(b["line"]), 4.0))
        b["dur_s"] = float(b["dur_s"])
        b["len"] = b["dur_s"]
    openings = []
    op = os.path.join(ep, "opening.json")
    if os.path.exists(op):
        o = json.load(open(op, encoding="utf-8"))
        for k, b in enumerate([x for x in o.get("beats", []) if x.get("img")]):
            openings.append({"gid": "op%d" % (k + 1), "img": b["img"],
                             "word": (b.get("word") or "").strip()})
    return beats, openings


def photo_of(path, photos):
    if path in photos:
        return photos[path]
    if path.lower().endswith((".mp4", ".mov", ".webm")):
        fs = R.video_frames(path)
        im = Image.open(fs[0] if isinstance(fs, list) else fs["files"][0]).convert("RGB")
        photos[path] = R.card_fit(R.brighten(R.apply_masks(im, R.MASKS.get(path))))
        return photos[path]
    im = R.brighten(R.apply_masks(Image.open(path).convert("RGB"), R.MASKS.get(path)))
    photos[path] = (R.fitcard(im, R.IMG_W * 4, R.IMG_H * 4)
                    if path.lower().endswith(".png") else
                    R.smart_cover(im, path, R.IMG_W * 4, R.IMG_H * 4))
    return photos[path]


def main(argv):
    ep = argv[1].rstrip("/")
    out = "/tmp/frames"
    ncards, nops = 4, 2
    i = 2
    while i < len(argv):
        if argv[i] == "--out":
            i += 1
            out = argv[i]
        elif argv[i] == "--cards":
            i += 1
            ncards = int(argv[i])
        elif argv[i] == "--openings":
            i += 1
            nops = int(argv[i])
        i += 1
    os.makedirs(out, exist_ok=True)
    R.load_masks(os.path.join(ep, "masks.csv"))
    beats, openings = load(ep)
    base = R.background()
    photos = {}
    made = []
    # كروت: نختار سطور فيهم كابشن حقيقي وتسميات
    cands = [b for b in beats if (b.get("cap") or "").strip() and (b.get("img") or "")]
    pick = cands[:ncards]
    for b in pick:
        ph = photo_of(b["img"], photos)
        t = max(0.5, min(2.0, b["len"] / 2.0))
        fr = R.frame(base, ph, b, t, 0.5, os.path.basename(ep))
        p = os.path.join(out, "card_%s.png" % (b.get("gid") or b.get("line")))
        fr.save(p)
        made.append(p)
    for k, ob in enumerate(openings[:nops]):
        ph = photo_of(ob["img"], photos)
        big = R.cover(ph, R.W, R.H)
        fr = R.opening_plate(big, ob["word"], ob["gid"])
        p = os.path.join(out, "opening_%s.png" % ob["gid"])
        fr.save(p)
        made.append(p)
    _gd = os.path.join("/workspace/gce/fline/assets", os.path.basename(ep))
    os.makedirs(_gd, exist_ok=True)
    json.dump({"w": R.W, "h": R.H, "safe": R.SAFE, "cards": R.TEXT_BOXES},
              open(os.path.join(_gd, "text_boxes.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"ep": ep, "frames": made,
                      "text_boxes": R.TEXT_BOXES}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
