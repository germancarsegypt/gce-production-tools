#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة بتعدّي على مجلد فاضي = بوابة بتعدّي لما المعلومة ناقصة.

**السبب:** المدخل الناقص فشل، مش إعفاء (RULES 78). ومع ذلك لقينا ٤ بوابات في شجرة
الإنتاج بترجع ٠ على مجلد **فاضي تمامًا**:
`check_label_bounds` («N/A — مفيش تسميات») · `check_latin` («PASS … 1 نص مفحوص»
على مجلد فاضي) · `check_numbers_words` («N/A — مفيش numbers.csv») ·
`check_bed_credit` («PASS: مفيش bed.csv»).

الفحص بيشغّل كل بوابة على مجلد مؤقت فاضي ويشوف كود الخروج:
- **٠ = عيب**: البوابة ادّعت إنها فحصت وهي مالقيتش حاجة تتفحص.
- ٢/٣/٤ = سليمة: بتقول «مش فاهم النداء» أو «فشل» أو «مش قادر».

**المستثنى:** أدوات مش بوابات على حلقة (زي `srclines` و`lines_io` اللي بتشتغل بلا
وسيط) — لازم سطر في `tools/EMPTY_INPUT_ALLOW.txt` بسبب مكتوب.

    python3 tools/check_empty_input.py --tree /path/to/production
    python3 tools/check_empty_input.py --tree . --json

كود الخروج: 0 مش أكتر من المسموح · 3 زاد · 1 خطأ.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ALLOW = os.path.join(HERE, "EMPTY_INPUT_ALLOW.txt")
DEFAULT_BASELINE = os.path.join(HERE, "EMPTY_INPUT_BASELINE.txt")


def read_pairs(path):
    out = {}
    if not os.path.exists(path):
        return out
    for ln in open(path, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = [x.strip() for x in ln.split("|")]
        if len(parts) == 2 and all(parts):
            out[parts[0]] = parts[1]
    return out


def read_baseline(path, tree):
    if not os.path.exists(path):
        return None
    key = os.path.realpath(tree)
    for ln in open(path, encoding="utf-8"):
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


# تجربتين: مجلد فاضي تمامًا، ومجلد فيه lines.txt بس. التانية بتمسك بوابة بتقرا
# نص الحلقة وتسمّيه «كابشن» أو «تطابق» — قياس على حاجة تانية.
FIXTURES = {"empty": {}, "lines": {"lines.txt": "سطر واحد للتجربة.\n"}}


def scan(tree, allow, timeout=60):
    gdir = os.path.join(tree, "gates")
    if not os.path.isdir(gdir):
        sys.stderr.write("مفيش gates/ في %s\n" % tree)
        raise SystemExit(2)
    passed, skipped, ran = [], [], 0
    for fx, files in FIXTURES.items():
        d = tempfile.mkdtemp(prefix="emptyep_")
        try:
            for name, body in files.items():
                with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
                    fh.write(body)
            for f in sorted(os.listdir(gdir)):
                if not f.endswith(".py") or f.startswith(("selftest_", "test_")):
                    continue
                if f in allow or ("%s@%s" % (f, fx)) in allow:
                    if f not in skipped:
                        skipped.append(f)
                    continue
                try:
                    r = subprocess.run([sys.executable, os.path.join(gdir, f), d],
                                       capture_output=True, text=True, timeout=timeout)
                    rc = r.returncode
                except subprocess.TimeoutExpired:
                    rc = "timeout"
                if fx == "empty":
                    ran += 1
                if rc == 0:
                    tag = f if fx == "empty" else "%s (%s)" % (f, fx)
                    if tag not in passed:
                        passed.append(tag)
        finally:
            shutil.rmtree(d, ignore_errors=True)
    return {"ran": ran, "passed_empty": passed, "allowed": skipped}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", default=os.path.dirname(HERE))
    ap.add_argument("--allow", default=DEFAULT_ALLOW)
    ap.add_argument("--baseline", default=DEFAULT_BASELINE)
    ap.add_argument("--write-baseline", action="store_true")
    ap.add_argument("--why", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    allow = read_pairs(a.allow)
    r = scan(a.tree, allow)
    n = len(r["passed_empty"])
    base = read_baseline(a.baseline, a.tree)
    if a.write_baseline:
        if len(a.why.strip()) < 10:
            print("ممنوع تكتب رقم مسموح بلا سبب — `--why` إجباري")
            return 1
        keep = []
        if os.path.exists(a.baseline):
            for ln in open(a.baseline, encoding="utf-8"):
                if ln.strip() and not ln.startswith("#") and \
                        os.path.realpath(ln.split(None, 1)[-1].strip()) != os.path.realpath(a.tree):
                    keep.append(ln.rstrip())
        keep.append("%d %s" % (n, os.path.realpath(a.tree)))
        open(a.baseline, "w", encoding="utf-8").write(
            "# بوابة بتعدّي على مجلد فاضي = بتعدّي لما المعلومة ناقصة. الرقم لكل شجرة.\n"
            "# <المسموح> <مسار الشجرة>\n" + "\n".join(keep) + "\n# %s\n" % a.why.strip())
        print("اتكتب المسموح: %d بوابة" % n)
        return 0
    if a.json:
        print(json.dumps(dict(r, baseline=base, count=n), ensure_ascii=False, indent=1))
    else:
        for g in r["passed_empty"]:
            print("بتعدّي على فاضي: gates/%s" % g)
        print("اتجربت: %d · عدّت على فاضي: %d · مستثناة: %d · المسموح: %s"
              % (r["ran"], n, len(r["allowed"]), "مش مسجل" if base is None else base))
    if base is None:
        print("FAIL: مفيش مسموح مسجل — سجّل الرقم بـ--write-baseline --why")
        return 3
    if n > base:
        print("FAIL: بوابات بتعدّي على فاضي زادت %d → %d" % (base, n))
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
