# -*- coding: utf-8 -*-
"""check_libs — كل مسار في فهرس مكتبة لازم يكون موجود. مش تحذير: فشل.

الاستخدام:
  python3 tools/check_libs.py --all
  python3 tools/check_libs.py --episode queue_v6/ep88

--all       يفحص كل lib_*.json في الجذر ويطبع جدول. rc=1 لو فيه ناقص، rc=2 لو الفهرس نفسه مساره ميت.
--episode   يفحص المكتبات اللي الحلقة بتستشهد بيها في beats.csv بس. rc=1 لو ناقص منها أي صورة.

كل مكتبة = fline/assets/lib_<code>/ + lib_<code>.json فيه dir وphotos[].file.
ممنوع dir يبدأ بـ/ أو /tmp: المسار لازم يبقى جوّه الشجرة.
"""
import csv
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_libs():
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "lib_*.json"))):
        code = os.path.basename(p)[4:-5]
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        out.append((code, d))
    return out


def check(code, d):
    """يرجّع (present, missing, dead_path)"""
    d_ = d.get("dir", "")
    dead = None
    if not d_ or d_.startswith("/"):
        dead = "مسار مطلق/فاضي: %r" % d_
    absd = d_ if os.path.isabs(d_) else os.path.join(ROOT, d_)
    if not os.path.isdir(absd):
        dead = dead or ("الفولدر مش موجود: %s" % d_)
    present, missing = [], []
    for p in d.get("photos", []):
        f = p.get("file")
        if absd and os.path.exists(os.path.join(absd, f)):
            present.append(f)
        else:
            missing.append(f)
    return present, missing, dead


def episode_libs(ep_dir):
    """أكواد المكتبات اللي الحلقة بتستشهد بيها"""
    codes = set()
    beats = os.path.join(ROOT, ep_dir, "beats.csv")
    files = []
    if os.path.exists(beats):
        with open(beats, encoding="utf-8") as fh:
            txt = fh.read().lower()
        for code in [c for c, _ in load_libs()]:
            if code.lower() in txt or ("lib_" + code.lower()) in txt:
                codes.add(code)
    if os.path.exists(beats):
        with open(beats, encoding="utf-8") as fh:
            files.append(beats)
    # لو الحلقة مش بتستشهد بأي مكتبة، مفيش حاجة تتفحص
    return codes


def main(argv):
    mode = "all"
    ep = None
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--all":
            mode = "all"
        elif a == "--episode":
            i += 1
            ep = argv[i]
            mode = "episode"
        else:
            sys.stderr.write("unknown arg %s\n" % a)
            return 64
        i += 1

    libs = load_libs()
    if mode == "episode":
        if not ep or not os.path.isdir(os.path.join(ROOT, ep)):
            sys.stderr.write("FAIL: مجلد الحلقة مش موجود: %r\n" % ep)
            return 2
        want = episode_libs(ep)
        libs = [(c, d) for c, d in libs if c in want]
        if not libs:
            print("check_libs: %s مش بتستشهد بأي مكتبة — مفيش حاجة تتفحص" % ep)
            return 0

    print("%-8s %-32s %6s %6s %6s  %s" % ("lib", "dir", "مطلوب", "موجود", "ناقص", "الحالة"))
    rc = 0
    for code, d in libs:
        present, missing, dead = check(code, d)
        total = len(d.get("photos", []))
        status = "OK"
        if dead:
            status = "DEAD_PATH"
            rc = 2
        elif missing:
            status = "MISSING"
            rc = max(rc, 1)
        print("%-8s %-32s %6d %6d %6d  %s" % (code, d.get("dir", ""), total, len(present), len(missing), status))
        if missing:
            for f in missing[:40]:
                print("        ناقص: %s" % f)
            if len(missing) > 40:
                print("        ... و%d كمان" % (len(missing) - 40))
        if dead:
            print("        %s" % dead)
    if rc:
        print("FAIL: فهرس مكتبة فيه مسار مش موجود (rc=%d). مفيش رندر على فهرس مكسور." % rc)
    else:
        print("PASS: كل مسارات المكتبات المفحوصة موجودة")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
