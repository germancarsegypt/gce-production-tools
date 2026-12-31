#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""أي ملف بايثون في مكانين = مصدر واحد + نسخة بتتولّد، والفحص بيثبت إنها مطابقة.

RULES 70 بتقول: «أي ملف بيتكتب في مكانين = مصدر واحد بس». القاعدة دي كانت مكتوبة،
ومع ذلك كان في الريبو `card_styles.py` في `tools/` و`card-templates/` — وواحد فيهم
اتصلح والتاني لأ: إصلاح «لوجو ناقص ميوقّعش الرندر» دخل على `tools/` وساب النسخة
بتوقّع. نفس الشكل اللي بيتكرر: إصلاح على مسار وسيب توأمه.

**القاعدة اللي مالهاش فحص بتتنسى.** ده الفحص.

كل اسم ملف بايثون بيتكرر في أكتر من مسار:
- مفيش إعلان → **فشل**. نفس الاسم في مكانين ومحدش عارف مين الأصل.
- فيه إعلان في `tools/DUP_GENERATED.txt` (`نسخة | أصل | سبب`) → لازم يكونوا
  متطابقين بايت ببايت، و`--write` بيجيب النسخة من الأصل. النسخة اللي بتتولّد
  مسموحة؛ النسخة اللي بتتعدّل بإيد لوحدها لأ.

    python3 tools/dup_modules.py
    python3 tools/dup_modules.py --write
    python3 tools/dup_modules.py --root /tmp/x --json

كود الخروج: 0 نضيف · 3 فيه تكرار · 1 خطأ.
"""
import argparse
import collections
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv",
             ".mypy_cache", ".pytest_cache", "build", "dist"}
# __init__.py مش وحدة متكررة: كل باكدج ليه واحد. مستثنى **بإعلان** مش بسكوت.
ALWAYS_OK = {"__init__.py"}
# ملفات نصية/إعدادات: نفس المحتوى في مكانين = نفس العيب. الصور والفيديو مش هنا
# — دي بيانات، والتكرار بينها ممكن يكون مقصود (نفس الصورة في بنكين).
TEXT_EXT = {".json", ".csv", ".md", ".txt", ".sh", ".yml", ".yaml", ".sql",
            ".toml", ".ini", ".cfg", ".html", ".js", ".css"}


def walk_files(root, pred):
    out = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for f in fn:
            if pred(f):
                out.append(os.path.join(dp, f))
    return out


def py_files(root):
    return walk_files(root, lambda f: f.endswith(".py"))


def rel(p, root):
    return os.path.relpath(p, root).replace(os.sep, "/")


def read_manifest(path):
    """{نسخة: (أصل, سبب)} — سطر بلا سبب = خطأ، مش إعفاء."""
    if not os.path.exists(path):
        return {}, []
    pairs, bad = {}, []
    for i, ln in enumerate(open(path, encoding="utf-8"), 1):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = [x.strip() for x in ln.split("|")]
        if len(parts) != 3 or not all(parts):
            bad.append("سطر %d في %s مالوش (نسخة | أصل | سبب)" % (i, os.path.basename(path)))
            continue
        pairs[parts[0]] = (parts[1], parts[2])
    return pairs, bad


def same(a, b):
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    return open(a, "rb").read() == open(b, "rb").read()


def scan(root, manifest_path, write=False):
    files = py_files(root)
    bybase = collections.defaultdict(list)
    for p in files:
        bybase[os.path.basename(p)].append(p)
    pairs, problems = read_manifest(manifest_path)
    findings = []
    info = []
    fixed = []
    for base in sorted(bybase):
        paths = bybase[base]
        if len(paths) < 2:
            continue
        if base in ALWAYS_OK:
            continue
        # كل مسار في المجموعة لازم يتغطى: يا أصل، يا نسخة معلنة من أصل.
        declared = {}
        for p in paths:
            r = rel(p, root)
            if r in pairs:
                declared[r] = pairs[r]
        undeclared = [rel(p, root) for p in paths if rel(p, root) not in declared
                      and not any(rel(p, root) == src for src, _why in pairs.values())]
        if undeclared:
            findings.append({
                "name": base,
                "kind": "بلا مصدر معلن",
                "paths": sorted(rel(p, root) for p in paths),
                "sizes": sorted(os.path.getsize(p) for p in paths),
            })
            continue
        for copy_rel, (src_rel, why) in sorted(declared.items()):
            cp = os.path.join(root, copy_rel)
            sp = os.path.join(root, src_rel)
            if not os.path.exists(sp):
                findings.append({"name": base, "kind": "الأصل مش موجود",
                                 "paths": [copy_rel, src_rel], "sizes": []})
                continue
            if write and not same(cp, sp):
                shutil.copyfile(sp, cp)
                fixed.append(copy_rel)
            if not same(cp, sp):
                findings.append({
                    "name": base,
                    "kind": "النسخة اختلفت عن الأصل",
                    "paths": [copy_rel, src_rel],
                    "sizes": [os.path.getsize(cp), os.path.getsize(sp)],
                })
    # ---- الملفات النصية/الإعدادات ----
    import hashlib
    text_files = walk_files(root, lambda f: os.path.splitext(f)[1].lower() in TEXT_EXT)
    byhash = collections.defaultdict(list)
    for p in text_files:
        try:
            if os.path.getsize(p) > 8_000_000:
                continue
            byhash[hashlib.sha256(open(p, "rb").read()).hexdigest()].append(p)
        except OSError:
            continue
    text_dups = 0
    for h, paths in sorted(byhash.items()):
        if len(paths) < 2:
            continue
        bases = {os.path.basename(x) for x in paths}
        if len(bases) > 1:
            # نفس المحتوى باسمين مختلفين: بيتسجل ومش بيفشل، لأن ده ممكن يكون
            # نسخة مقصودة باسم تاني (زي ملفين README). اللي بيفشل هو نفس الاسم.
            info.append("نفس المحتوى باسمين: %s"
                        % " · ".join(sorted(rel(x, root) for x in paths)))
            continue
        text_dups += 1
        rels = sorted(rel(x, root) for x in paths)
        declared = [r for r in rels if r in pairs]
        srcs = {s for s, _w in pairs.values()}
        undeclared = [r for r in rels if r not in declared and r not in srcs]
        if undeclared:
            findings.append({"name": os.path.basename(paths[0]),
                             "kind": "ملف نصي مكرر بلا مصدر معلن",
                             "paths": rels, "sizes": [os.path.getsize(paths[0])]})
            continue
        for copy_rel, (src_rel, _why) in sorted(pairs.items()):
            if copy_rel not in rels:
                continue
            cp, sp = os.path.join(root, copy_rel), os.path.join(root, src_rel)
            if not os.path.exists(sp):
                findings.append({"name": os.path.basename(paths[0]),
                                 "kind": "الأصل مش موجود", "paths": [copy_rel, src_rel],
                                 "sizes": []})
                continue
            if write and not same(cp, sp):
                shutil.copyfile(sp, cp)
                fixed.append(copy_rel)
            if not same(cp, sp):
                findings.append({"name": os.path.basename(paths[0]),
                                 "kind": "النسخة اختلفت عن الأصل",
                                 "paths": [copy_rel, src_rel],
                                 "sizes": [os.path.getsize(cp), os.path.getsize(sp)]})
    return {"files": len(files), "text_files": len(text_files), "text_dups": text_dups,
            "info": info, "findings": findings, "fixed": fixed,
            "problems": problems, "pairs": len(pairs)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(HERE))
    ap.add_argument("--manifest", default=os.path.join(HERE, "DUP_GENERATED.txt"))
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not os.path.isdir(a.root):
        print("مجلد مش موجود: %s" % a.root)
        return 1
    r = scan(a.root, a.manifest, write=a.write)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        for f in r["findings"]:
            print("FAIL [%s] %s: %s" % (f["kind"], f["name"], " · ".join(f["paths"])))
        for p in r["problems"]:
            print("FAIL إعلان: %s" % p)
        for x in r["info"]:
            print("معلومة: %s" % x)
        for x in r["fixed"]:
            print("اتجابت من الأصل: %s" % x)
        if not r["findings"] and not r["problems"]:
            print("OK: مفيش ملف في مكانين بلا مصدر — %d بايثون · %d نصي · %d نسخة معلنة"
                  % (r["files"], r["text_files"], r["pairs"]))
    bad = bool(r["findings"]) or bool(r["problems"])
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
