#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار سلبي+إيجابي لكل بوابة في gate_all — في نفس التشغيل.

    python3 gates/selftest_gates.py [ep] [video]

لكل بوابة: مدخل سيء مزروع لازم يفشل (كود ≠ ٠)، والحلقة الحقيقية لازم تعدّي.
البوابات اللي معروف إنها بتفشل على s99 لسبب محتوى مسجّل بتتسجل استثناء صريح.
"""
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "queue_v6/s99")
VID = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "s99_short.mp4")

# استثناءات موثّقة: بوابة بتفشل على s99 لسبب محتوى حقيقي (مش عيب بوابة)
KNOWN_EP_FAIL = {"check_hook.py": "سطر s99 الأول تعريفي مش تعارض — عيب محتوى مسجّل",
                 "check_suitability.py": "بوابة توجيه: s99 نفسها not-suitable — ده حكمها الصح"}

BAD_EP = "/tmp/stg_bad_ep"
BAD_EP2 = "/tmp/stg_bad_ep2"
BAD_VID = "/tmp/stg_bad.mp4"


def build():
    for d in (BAD_EP, BAD_EP2):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
    open(os.path.join(BAD_EP, "beats.csv"), "w").write("line,dur_s,cap,img\n1,3,سطر,x.png\n")
    open(os.path.join(BAD_EP, "card_texts.csv"), "w").write("line,text\n1,نص\n")
    open(os.path.join(BAD_EP, "numbers.csv"), "w").write("value,number,unit,source\n1,١,كم,بلا\n")
    open(os.path.join(BAD_EP, "sources.txt"), "w").write("# بلا مصادر\n")
    open(os.path.join(BAD_EP, "script.txt"), "w").write("x\n")
    # حلقة مسمومة: لاتيني على الشاشة + نص برّه الهامش
    open(os.path.join(BAD_EP2, "beats.csv"), "w").write("line,dur_s,cap,img,l1\n1,3,سطر,x.png,كلمة Turbo\n")
    open(os.path.join(BAD_EP2, "card_texts.csv"), "w").write("line,text\n1,كلمة Turbo\n")
    json.dump({"w": 1000, "h": 1150, "cards": {"c01": {
        "texts": [{"s": "كلمة Turbo", "bbox": [0, 10, 60, 90]}], "panels": [], "photo": "x.png"}}},
        open(os.path.join(BAD_EP2, "card_frames.json"), "w"), ensure_ascii=False)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=black:s=320x240:d=2", "-r", "30", BAD_VID], check=True)


def run(gate, args):
    p = subprocess.run([sys.executable, os.path.join(HERE, gate)] + args,
                       capture_output=True, text=True, timeout=(300 if "check_photos" in gate else 90))
    out = (p.stdout or p.stderr).strip().splitlines()
    return p.returncode, (out[-1][:60] if out else "")


def plan():
    s = open(os.path.join(ROOT, "gate_all.py"), encoding="utf-8").read()
    return re.findall(r'\("((?:check|scan)[a-z_]*\.py)",\s*\[([^\]]*)\]\)', s)


def main():
    build()
    good = {"ep": EP, "video": VID, "script": os.path.join(EP, "script.txt"),
            "cf": os.path.join(EP, "card_frames.json"),
            "frames": "/tmp/stg_good_frames", "srcdir": EP}
    bad_frames = "/tmp/stg_bad_frames"
    os.makedirs(good["frames"], exist_ok=True)
    os.makedirs(bad_frames, exist_ok=True)
    for i in range(6):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(4 + i * 3), "-i", VID,
                        "-frames:v", "1", os.path.join(good["frames"], "f%d.png" % i)], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "color=c=black:s=270x480:d=0.1", "-frames:v", "1",
                        os.path.join(bad_frames, "f%d.png" % i)], check=True)
    # الهامش بيقرا card_frames.json من fline/assets/<ep> — فالمدخل السيء لازم يبقى هناك
    _bad_assets = os.path.join(ROOT, "fline", "assets", "stg_bad")
    os.makedirs(_bad_assets, exist_ok=True)
    json.dump({"w": 1000, "h": 1150, "cards": {"c01": {
        "texts": [{"s": "كلمة Turbo", "bbox": [0, 10, 60, 90]}], "panels": [], "photo": "x.png"}}},
        open(os.path.join(_bad_assets, "card_frames.json"), "w"), ensure_ascii=False)
    bad = {"ep": "stg_bad", "video": BAD_VID, "script": os.path.join(BAD_EP, "script.txt"),
           "cf": os.path.join(ROOT, "fline/assets/stg_bad/card_frames.json"), "frames": bad_frames,
           "srcdir": BAD_EP}
    bad2 = dict(bad, ep=BAD_EP2, script=os.path.join(BAD_EP2, "script.txt"))
    rows, fails = [], []
    for name, argstr in plan():
        if name == "check_density.py":
            keys = ["frames"]
        elif name == "check_sources.py":
            keys = ["srcdir"]
        else:
            keys = [k.strip() for k in argstr.split(",") if k.strip()]
        gargs = [good.get(k, k) for k in keys]
        bargs = [bad.get(k, k) for k in keys]
        rc_g, msg_g = run(name, gargs)
        rc_b, msg_b = run(name, bargs)
        if rc_b == 0:                       # جرّب الحلقة المسمومة التانية
            rc_b2, msg_b2 = run(name, [bad2.get(k, k) for k in keys])
            if rc_b2 != 0:
                rc_b, msg_b = rc_b2, msg_b2
        ok_bad = rc_b != 0
        ok_good = rc_g == 0 or name in KNOWN_EP_FAIL
        rows.append((name, rc_b, rc_g, ok_bad and ok_good))
        if not ok_bad:
            fails.append("%s عدّت على مدخل سيء (rc=0)" % name)
        if not ok_good:
            fails.append("%s رفضت الحلقة الحقيقية (rc=%d) — %s" % (name, rc_g, msg_g))
    for name, rc_b, rc_g, ok in rows:
        print("%s %-24s سيء=%-3d حقيقي=%-3d" % ("OK  " if ok else "!!  ", name, rc_b, rc_g))
    for f in fails:
        print("  FAIL:", f)
    print("-- %d/%d بوابة ليها اختبار سلبي شغال" % (sum(1 for r in rows if r[3]), len(rows)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
