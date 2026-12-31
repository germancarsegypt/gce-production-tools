#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""كل رقم توقيت في كود رندر لازم يكون له سطر: من الجدول، أو دين مكتوب.

RULES 85: التوقيت بيتقرا من جدول الحلقة، وأي ثابت توقيت في كود رندر = عيب.
القاعدة دي كانت مكتوبة برضه من غير فحص، والنتيجة إن الرندررز التلاتة كان فيهم
`GAP` بـ0.6 و0.6 و0.8 ومحدش واخد باله.

الفحص بيدوّر على حاجتين في كل ملف رندر:
1. **ثوابت توقيت** على مستوى الوحدة (`GAP` · `LEAD` · `TAIL` · `SHOW_AT` · ...).
2. **رجوع صامت**: `float(b.get("gap_after") or GAP)` — الغياب **والصفر** بيتحولوا
   لثابت في الكود. ده مش ثابت مسموح، ده قرار متخفي.

كل واحدة لازم يكون لها سطر في `tools/TIMING_ALLOW.txt`:
    <ملف>:<الاسم> | justified | السبب: ليه الرقم مش من الجدول
    <ملف>:<الاسم> | debt      | السبب + OPEN_DEBT: إيه اللي بيقفله
سطر بلا سبب = مش إعفاء. `debt` بيتحسب ويتبعت في الخرج كل مرة — الدين اللي محدش
بيشوفه بيبقى ذكرى.

    python3 tools/check_timing_constants.py
    python3 tools/check_timing_constants.py --json

كود الخروج: 0 كل رقم له سطر · 3 فيه رقم بلا سطر · 1 خطأ.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RENDERERS = ["render_short.py", "add_audio.py", "tools/render30.py", "render_ep_group.py"]
TIMING_NAMES = {"LEAD", "GAP", "TAIL", "DIP", "SHOW_AT", "OFFSET", "DELAY",
                "FADE", "HOLD", "PAD", "LEAD_IN", "TAIL_OUT", "SHOW_AT_S"}
TIMING_SUFFIX = ("_S", "_SEC", "_SECS")
ASSIGN = re.compile(r"^([A-Z][A-Z0-9_]*) *= *(\(?[0-9][0-9., ]*\)?) *($|#)")
# `LEAD, GAP, TAIL = 0.4, 0.6, 0.4` — التعيين المتعدد هو اللي كان بيخلي
# التلاتة يعدّوا من غير ما حد يشوفهم.
MULTI = re.compile(r"^((?:[A-Z][A-Z0-9_]*)(?: *, *[A-Z][A-Z0-9_]*)+) *= *(.+)$")
FALLBACK = re.compile(r"\.get\(\"([a-z_]+)\"\) *or *([A-Z][A-Z0-9_]*)")


def is_timing(name):
    return name in TIMING_NAMES or name.endswith(TIMING_SUFFIX)


def read_allow(path):
    """{مفتاح: (نوع, سبب)} — سطر بلا سبب أو بنوع مش معروف = خطأ، مش إعفاء."""
    out, bad = {}, []
    if not os.path.exists(path):
        return out, bad
    for i, ln in enumerate(open(path, encoding="utf-8"), 1):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = [x.strip() for x in ln.split("|")]
        if len(parts) != 3 or not all(parts):
            bad.append("سطر %d: مالوش (مفتاح | نوع | سبب)" % i)
            continue
        key, kind, why = parts
        if kind not in ("justified", "debt"):
            bad.append("سطر %d: النوع «%s» مش justified ولا debt" % (i, kind))
            continue
        if kind == "debt" and "OPEN_DEBT" not in why:
            bad.append("سطر %d: دين بلا إشارة لـOPEN_DEBT — الدين بيتكتب مكانه" % i)
            continue
        out[key] = (kind, why)
    return out, bad


def split_top(s):
    """تقسيم بفواصل على المستوى الأعلى بس — `float(x.get("a") or 0.6)` حتة واحدة."""
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def scan(root, allow_path, renderers=None):
    allow, problems = read_allow(allow_path)
    rows, missing_files = [], []
    for rel in (renderers or RENDERERS):
        p = os.path.join(root, rel)
        if not os.path.exists(p):
            missing_files.append(rel)
            continue
        src = open(p, encoding="utf-8").read().splitlines()
        for n, ln in enumerate(src, 1):
            mm = MULTI.match(ln)
            if mm:
                names = [x.strip() for x in mm.group(1).split(",")]
                vals = split_top(mm.group(2))
                for k, nm in enumerate(names):
                    if is_timing(nm):
                        rows.append({"file": rel, "name": nm, "line": n,
                                     "kind": "ثابت", "value": vals[k] if k < len(vals) else "?"})
                continue
            m = ASSIGN.match(ln)
            if m and is_timing(m.group(1)):
                rows.append({"file": rel, "name": m.group(1), "line": n,
                             "kind": "ثابت", "value": m.group(2).strip()})
            for fm in FALLBACK.finditer(ln):
                rows.append({"file": rel, "name": "@" + fm.group(1), "line": n,
                             "kind": "رجوع صامت", "value": fm.group(2)})
    for r in rows:
        key = "%s:%s" % (r["file"], r["name"])
        if key in allow:
            r["allow"] = allow[key][0]
            r["why"] = allow[key][1]
    unused = [k for k in allow if k not in {"%s:%s" % (r["file"], r["name"]) for r in rows}]
    return {"rows": rows, "problems": problems, "missing_files": missing_files,
            "unused": unused}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--allow", default=os.path.join(HERE, "TIMING_ALLOW.txt"))
    ap.add_argument("--renderer", action="append", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = scan(a.root, a.allow, a.renderer)
    unreg = [x for x in r["rows"] if "allow" not in x]
    debt = [x for x in r["rows"] if x.get("allow") == "debt"]
    just = [x for x in r["rows"] if x.get("allow") == "justified"]
    if a.json:
        print(json.dumps(dict(r, unregistered=len(unreg), debt=len(debt),
                              justified=len(just)), ensure_ascii=False, indent=1))
    else:
        for x in unreg:
            print("FAIL [%s بلا سطر] %s:%d  %s = %s"
                  % (x["kind"], x["file"], x["line"], x["name"], x["value"]))
        for p in r["problems"]:
            print("FAIL إعلان: %s" % p)
        for u in r["unused"]:
            print("FAIL إعلان ميت: %s — الثابت اتشال والسطر فضل" % u)
        for x in debt:
            print("دين: %s:%d  %s = %s — %s" % (x["file"], x["line"], x["name"], x["value"], x["why"]))
        if r["missing_files"]:
            print("مش موجود: %s" % " · ".join(r["missing_files"]))
        if not unreg and not r["problems"] and not r["unused"]:
            print("OK: كل رقم توقيت له سطر — %d رقم · %d مبرر · %d دين"
                  % (len(r["rows"]), len(just), len(debt)))
    bad = bool(unreg) or bool(r["problems"]) or bool(r["unused"])
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
