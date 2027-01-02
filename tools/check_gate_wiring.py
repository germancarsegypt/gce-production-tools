#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة مكتوبة ومحدش بينادي عليها = مش بوابة. الأداة دي بتعدّها.

**السبب:** في شجرة الإنتاج ٧٥ ملف في `gates/`، و`gate_all.py` بيسّمّي ٥٦ منهم.
الباقي موجود في الشجرة، شكله بوابة، وليه `__main__`، ومحدش بينادي عليه — يعني
التقرير بيطلع أخضر وهو مش بيفحصه. نفس عيب «أداة بتتحسب موجودة وهي مش موصولة».

**الفحص:** كل `gates/*.py` فيه `if __name__ == "__main__"` = بوابة. لو اسمها مش
موجود في `gate_all.py` → **بوابة مش موصولة**. الملفات اللي مالهاش `__main__` هي
وحدات مساعدة (مش بوابات) وبتتخطى بقاعدة مكتوبة، مش بقايمة إعفاءات.

**الدين المسموح:** الرقم الحالي متسجل في `tools/GATE_WIRING_BASELINE.txt`.
الفحص بيفشل لو الرقم **كبر** — يعني بوابة جديدة اتكتبت ومحدش وصّلها. الرقم اللي
بينزل بيتكتب من جديد بـ`--write-baseline --why`، والسبب إجباري.

    python3 tools/check_gate_wiring.py --tree /path/to/production
    python3 tools/check_gate_wiring.py --tree . --json

كود الخروج: 0 مش أكبر من المسموح · 3 زادت · 1 خطأ.
"""
import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BASELINE = os.path.join(HERE, "GATE_WIRING_BASELINE.txt")
# المشغّلين: gate_all.py (شجرة الإنتاج) وgates/SUITE_RENDER.txt (ريبو الأدوات).
# الاثنين بيتقروا — القياس لازم يكون على الشرط اللي بيشتغل فعلًا في الشجرة دي.
RUNNERS = ["gate_all.py", "tools/gate_all.py"]
SUITE = ["gates/SUITE_RENDER.txt", "SUITE_RENDER.txt"]


def runner_path(tree):
    for r in RUNNERS:
        p = os.path.join(tree, r)
        if os.path.exists(p):
            return p
    return None


def scan(tree):
    rp = runner_path(tree)
    if not rp:
        sys.stderr.write("مفيش gate_all.py في %s — مفيش مشغّل بوابات أعرفه\n" % tree)
        raise SystemExit(2)
    runner = io.open(rp, encoding="utf-8", errors="ignore").read()
    named = set(re.findall(r"[\"']([A-Za-z0-9_]+)\.py[\"']", runner))
    for sp in SUITE:
        sp = os.path.join(tree, sp)
        if os.path.exists(sp):
            for ln in io.open(sp, encoding="utf-8", errors="ignore"):
                ln = ln.strip()
                if ln and not ln.startswith("#"):
                    named.add(ln.split()[0].replace(".py", "").split("/")[-1])
            rp = rp + " + " + sp
    gdir = os.path.join(tree, "gates")
    if not os.path.isdir(gdir):
        sys.stderr.write("مفيش مجلد gates/ في %s\n" % tree)
        raise SystemExit(2)
    # وحدة مساعدة = مالهاش __main__، **أو** بوابة تانية بتستوردها كوحدة.
    # `read_lines` عندها __main__ (بتشتغل من سطر الأوامر) بس بوابتين بيستوردوها —
    # فعدّها «بوابة مش موصولة» بيلوّث الرقم. القاعدة ميكانيكية مش بالاسم.
    imported = set()
    for f in sorted(os.listdir(gdir)):
        if not f.endswith(".py"):
            continue
        src = io.open(os.path.join(gdir, f), encoding="utf-8", errors="ignore").read()
        for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z0-9_]+)", src, re.M):
            if m.group(1) + ".py" != f:
                imported.add(m.group(1))
    gates, libs, wired, unwired = 0, [], [], []
    for f in sorted(os.listdir(gdir)):
        if not f.endswith(".py"):
            continue
        src = io.open(os.path.join(gdir, f), encoding="utf-8", errors="ignore").read()
        stem = f[:-3]
        # ملفات الاختبار مش بوابات: `selftest_*` و`test_*` بتختبر غيرها.
        # عدّها «بوابة مش موصولة» بيلوّث الرقم بنفس عيب read_lines.
        if stem.startswith(("selftest_", "test_")):
            libs.append(stem)
            continue
        if "__main__" not in src or stem in imported:
            libs.append(stem)          # وحدة مساعدة، مش بوابة
            continue
        gates += 1
        (wired if stem in named else unwired).append(stem)
    return {"runner": rp, "gates": gates, "wired": wired, "unwired": unwired,
            "libs": libs, "named_in_runner": len(named)}


def read_baseline(path, tree):
    """المسموح لكل شجرة على حدة — الشجرة هي المفتاح، مش رقم واحد للكل."""
    if not os.path.exists(path):
        return None
    key = os.path.realpath(tree)
    for ln in io.open(path, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split(None, 1)
        if len(parts) == 2 and os.path.realpath(parts[1].strip()) == key:
            try:
                return int(parts[0])
            except ValueError:
                return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", default=os.path.dirname(HERE))
    ap.add_argument("--baseline", default=DEFAULT_BASELINE)
    ap.add_argument("--write-baseline", action="store_true")
    ap.add_argument("--why", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = scan(a.tree)
    n = len(r["unwired"])
    base = read_baseline(a.baseline, a.tree)
    if a.write_baseline:
        if len(a.why.strip()) < 10:
            print("ممنوع تكتب رقم مسموح بلا سبب — `--why` إجباري")
            return 1
        keep = []
        if os.path.exists(a.baseline):
            for ln in io.open(a.baseline, encoding="utf-8"):
                if ln.strip() and not ln.startswith("#") and os.path.realpath(ln.split(None, 1)[-1].strip()) != os.path.realpath(a.tree):
                    keep.append(ln.rstrip())
        keep.append("%d %s" % (n, os.path.realpath(a.tree)))
        io.open(a.baseline, "w", encoding="utf-8").write(
            "# بوابة غير موصولة = مش بوابة. الرقم لكل شجرة، وممنوع يزيد.\n"
            "# <المسموح> <مسار الشجرة>\n" + "\n".join(keep) + "\n# %s\n" % a.why.strip())
        print("اتكتب المسموح: %d بوابة غير موصولة" % n)
        return 0
    if a.json:
        print(json.dumps(dict(r, unwired_count=n, baseline=base), ensure_ascii=False, indent=1))
    else:
        for g in r["unwired"]:
            print("غير موصولة: gates/%s.py" % g)
        print("بوابات: %d · موصولة: %d · غير موصولة: %d · وحدات مساعدة: %d · المسموح: %s"
              % (r["gates"], len(r["wired"]), n, len(r["libs"]),
                 "مش مسجل" if base is None else base))
    if base is None:
        print("FAIL: مفيش مسموح مسجل — سجّل الرقم بـ--write-baseline --why")
        return 3
    if n > base:
        print("FAIL: البوابات غير الموصولة زادت %d → %d — بوابة اتكتبت ومحدش وصّلها" % (base, n))
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
