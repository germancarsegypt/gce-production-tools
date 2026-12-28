#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""صوت حلقة عند حلقة تانية — فحص بلا مفاتيح.

**العيب اللي بيمسكه:** المانيفست بيثبت إن ملفات الحلقة ما اتغيّرتش بعد ما اتكتب،
بس **مش بيثبت إنها متكررة في حلقة تانية**. لو الصوت اتنقل بالنسخ (زي pp1 ·
pp2out · pp2out2: صوت «سير الكاتينة» جوّه حلقة الحساس)، المانيفست بيتكتب على
الصوت الغلط وبيبقى سليم ١٠٠٪ — والغلط بيعدّي.

الفحص ده بيدوّر على **نفس بصمة الملف في أكتر من حلقة**. ملف واحد في حلقتين
معناه إن واحدة منهم بتتكلم بكلام التانية — ومفيش تفسير تاني.

    python3 tools/vo_dupes.py --root queue
    python3 tools/vo_dupes.py --root queue --index out/vo_index.json

كود الخروج: ٠ نضيف · ٣ فيه تكرار بين حلقات · ٢ استخدام غلط.
مفيش شبكة ومفيش مفاتيح: بصمات ملفات محلية.
"""
import argparse
import hashlib
import json
import os
import sys


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def is_episode(d):
    """حلقة = كروت + مجلد صوت. ده اللي الريندر محتاجه."""
    return (os.path.isdir(os.path.join(d, "vo"))
            and (os.path.exists(os.path.join(d, "cards.csv"))
                 or os.path.exists(os.path.join(d, "vo", "manifest.json"))))


def find_episodes(root, depth=3):
    root = os.path.abspath(root)
    out = []
    base_depth = root.rstrip("/").count("/")
    for dirpath, dirnames, _ in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "__pycache__"]
        if is_episode(dirpath):
            out.append(dirpath)
            dirnames[:] = []          # جوه الحلقة مفيش حلقات
            continue
        if dirpath.rstrip("/").count("/") - base_depth >= depth:
            dirnames[:] = []
    return sorted(out)


def index(episodes, cache_path=None):
    cache = {}
    if cache_path and os.path.exists(cache_path):
        try:
            cache = json.load(open(cache_path, encoding="utf-8"))
        except Exception:
            cache = {}
    idx, new_cache = {}, {}
    for ep in episodes:
        vo = os.path.join(ep, "vo")
        files = {}
        for name in sorted(os.listdir(vo)):
            if not name.endswith(".wav"):
                continue
            p = os.path.join(vo, name)
            st = os.stat(p)
            key = "%s|%d|%d" % (p, st.st_size, int(st.st_mtime))
            h = cache.get(key) or sha256_file(p)
            new_cache[key] = h
            files[name] = {"sha256": h, "bytes": st.st_size}
        idx[ep] = files
    return idx, new_cache


def analyse(idx):
    """بيرجّع (مشاكل, تحذيرات). المشكلة = نفس الملف في حلقتين."""
    problems, warnings = [], []
    where = {}
    for ep, files in idx.items():
        for name, meta in files.items():
            where.setdefault(meta["sha256"], []).append((ep, name))
    for h, places in sorted(where.items()):
        eps = sorted({p[0] for p in places})
        if len(eps) > 1:
            problems.append({"sha256": h[:12],
                             "episodes": [os.path.basename(e) for e in eps],
                             "files": [os.path.basename(p[0]) + "/" + p[1] for p in places],
                             "why": "نفس الملف في %d حلقات — واحدة منهم بتتكلم بكلام التانية" % len(eps)})
        elif len(places) > 1:
            warnings.append({"sha256": h[:12], "episode": os.path.basename(eps[0]),
                             "files": [p[1] for p in places],
                             "why": "نفس الملف مكرر جوه نفس الحلقة (ممكن سطر متكرر عن قصد)"})
    return problems, warnings


def main():
    ap = argparse.ArgumentParser(description="نفس صوت في أكتر من حلقة — فحص بلا مفاتيح")
    ap.add_argument("--root", required=True, help="المجلد اللي فيه الحلقات (مثلًا queue)")
    ap.add_argument("--index", default="", help="اكتب فهرس البصمات JSON هنا")
    ap.add_argument("--cache", default="", help="كاش البصمات (أسرع في التشغيل المتكرر)")
    ap.add_argument("--depth", type=int, default=3)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not os.path.isdir(a.root):
        sys.stderr.write("مجلد مش موجود: %s\n" % a.root)
        return 2
    episodes = find_episodes(a.root, a.depth)
    if not episodes:
        sys.stderr.write("مفيش حلقات تحت %s (حلقة = cards.csv + vo/)\n" % a.root)
        return 2
    idx, cache = index(episodes, a.cache or None)
    problems, warnings = analyse(idx)
    if a.index:
        os.makedirs(os.path.dirname(os.path.abspath(a.index)), exist_ok=True)
        json.dump(idx, open(a.index, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if a.cache:
        os.makedirs(os.path.dirname(os.path.abspath(a.cache)), exist_ok=True)
        json.dump(cache, open(a.cache, "w", encoding="utf-8"))
    if a.json:
        print(json.dumps({"episodes": len(idx), "problems": problems,
                          "warnings": warnings}, ensure_ascii=False, indent=1))
    else:
        total = sum(len(f) for f in idx.values())
        print("حلقات: %d · ملفات صوت: %d · بصمات فريدة: %d"
              % (len(idx), total, len({m["sha256"] for f in idx.values() for m in f.values()})))
        for p in problems:
            print("  ✗ %s" % p["why"])
            print("     %s" % " · ".join(p["files"]))
        for w in warnings:
            print("  · %s: %s" % (w["episode"], w["why"]))
        if not problems:
            print("مفيش صوت مشترك بين حلقات")
    return 3 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
