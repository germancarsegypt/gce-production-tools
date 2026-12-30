#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بصمة الصوت — الحلقة بتعلن ملفاتها، والريندر بيتحقق بدل ما يدوّر.

**العيب اللي الملف ده بيقفله:** `render30` كان بياخد **أي** `.wav` في `vo/`
ويطابق بالرقم اللي في آخر اسم الملف، والتحقق الوحيد كان `durations.csv` — وده
ملف بيتقرا من **نفس المجلد**. صوت قديم + `durations.csv` قديم معاه = عدد
مطابق وريندر بيمشي، والحلقة تطلع بصوت حلقة تانية. حصل فعلًا في ريلدرات
pp1 · pp2out · pp2out2 (صوت «سير الكاتينة» على كروت «حساس حرارة المية»).

**اللي بيعمله:** `vo/manifest.json` بيتكتب مرة وقت توليد الصوت، وفيه:
  - `script_sha256`: بصمة نص الحلقة (اللي المفروض يكون منطوق)
  - لكل سطر: اسم الملف + المدة + بصمة الملف نفسه

البصمة بتكسر الحلقة لأنها جاية من **حاجة تالتة** (نص السكربت)، مش من نفس
المجلد اللي بنتحقق منه.

    python3 tools/vo_manifest.py --build queue/ep24      # مرة واحدة بعد توليد الصوت
    python3 tools/vo_manifest.py --verify queue/ep24     # قبل أي رندر

كود الخروج: ٠ تمام · ٤ ناقص أو مش مطابق · ٢ استخدام غلط.
"""
import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys

PATTERN_DEFAULT = "line_{n:03d}.wav"
MANIFEST = "manifest.json"
VERSION = 1


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def spoken_lines(ep):
    """السطور المنطوقة بالترتيب — من السكربت، لأن الصوت بيتولد منه.

    كان بياخد cards.csv (عمود sub) وده **ضغط للسطر** مش السطر المنطوق. أي حلقة
    كارتاتها مختلفة عن السكربت كانت بصمتها بتوصف حاجة والصوت حاجة تانية،
    فكل فحص تفريغ كان بيقارن غلط (اتكشف على ep40 سطر ٣٩).
    """
    for _p in (os.path.join(ep, "script.txt"),
               os.path.join("fline", os.path.basename(ep.rstrip("/")), "script.txt"),
               os.path.join(ep, "lines.txt")):
        if os.path.exists(_p):
            out = []
            for _ln in open(_p, encoding="utf-8"):
                _ln = _ln.rstrip("\n")
                if not _ln.strip() or _ln.startswith("#"):
                    continue
                _parts = _ln.split("|")
                if len(_parts) >= 3 and _parts[0].strip().isdigit():
                    out.append(_parts[2].strip())
                elif "|" not in _ln:
                    out.append(_ln.strip())
            if out:
                return out, None
    cards = os.path.join(ep, "cards.csv")
    if not os.path.exists(cards):
        return None, "مفيش script.txt ولا cards.csv في %s" % ep
    rows = list(csv.DictReader(open(cards, encoding="utf-8-sig")))
    if not rows:
        return None, "cards.csv فاضي"
    out = []
    for i, r in enumerate(rows, 1):
        t = (r.get("sub") or r.get("title") or "").strip()
        if not t:
            return None, "كارت %d مالوش نص منطوق" % i
        out.append(t)
    return out, None


def script_hash(ep):
    lines, err = spoken_lines(ep)
    if err:
        return None, None, err
    # \n بين السطور: ترتيب السطور جزء من النص، وأي إعادة ترتيب بتغيّر البصمة
    return sha256_text("\n".join(lines)), lines, None


def probe_dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return round(float((r.stdout or "").strip()), 3)
    except ValueError:
        return None


def build(ep, pattern=PATTERN_DEFAULT, force=False):
    sh, lines, err = script_hash(ep)
    if err:
        print("مش قادر أبني المانيفست: %s" % err, file=sys.stderr)
        return 2
    vo = os.path.join(ep, "vo")
    path = os.path.join(vo, MANIFEST)
    if os.path.exists(path) and not force:
        print("المانيفست موجود بالفعل: %s\n  --force لو عايز تعيد بناءه "
              "(هيغيّر البصمات ويسمح بتغيير الصوت — إنت متأكد؟)" % path, file=sys.stderr)
        return 2
    entries = []
    for n, text in enumerate(lines, 1):
        name = pattern.format(n=n)
        p = os.path.join(vo, name)
        if not os.path.exists(p):
            print("مفيش صوت للسطر %d: %s" % (n, p), file=sys.stderr)
            return 4
        dur = probe_dur(p)
        if dur is None:
            print("مش قادر أقرا مدة %s" % p, file=sys.stderr)
            return 4
        entries.append({"n": n, "file": name, "dur": dur,
                        "sha256": sha256_file(p), "text_sha256": sha256_text(text)})
    data = {"version": VERSION, "episode": os.path.basename(ep.rstrip("/")),
            "script_sha256": sh, "lines": entries}
    os.makedirs(vo, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("اتبنى: %s · %d سطر · بصمة النص %s" % (path, len(entries), sh[:12]))
    return 0


def verify(ep):
    """بيرجّع (ok, problems[], manifest) — والمشاكل بصيغة مفهومة مش exception."""
    vo = os.path.join(ep, "vo")
    path = os.path.join(vo, MANIFEST)
    problems = []
    if not os.path.exists(path):
        problems.append("مفيش vo/manifest.json — الصوت مش موثّق، ومفيش طريقة أتأكد "
                        "إنه بتاع الحلقة دي. ابنيه: python3 tools/vo_manifest.py --build %s"
                        % ep)
        return False, problems, None
    try:
        m = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        problems.append("vo/manifest.json مش مقروء: %s" % e)
        return False, problems, None
    sh, lines, err = script_hash(ep)
    if err:
        problems.append(err)
        return False, problems, m
    if m.get("script_sha256") != sh:
        problems.append("نص الحلقة اتغيّر بعد ما الصوت اتولد (بصمة السكربت مختلفة) — "
                        "الصوت مش بتاع النص الحالي. أعد توليد الصوت أو اربط المانيفست بالنص الصح.")
    entries = m.get("lines") or []
    if len(entries) != len(lines):
        problems.append("المانيفست فيه %d سطر والكروت فيها %d" % (len(entries), len(lines)))
    for e in entries:
        n = e.get("n")
        p = os.path.join(vo, e.get("file") or "")
        if not e.get("file") or not os.path.exists(p):
            problems.append("سطر %s: الملف %r مش موجود" % (n, e.get("file")))
            continue
        if sha256_file(p) != e.get("sha256"):
            problems.append("سطر %s: %s اتغيّر بعد المانيفست (بصمة الملف مختلفة) — "
                            "مش هينفع أرندر صوت مش موثّق" % (n, e["file"]))
            continue
        d = probe_dur(p)
        if d is not None and abs(d - float(e.get("dur") or 0)) > 0.05:
            problems.append("سطر %s: المدة اتغيّرت (%.2f → %.2f)" % (n, float(e.get("dur") or 0), d))
        if n and 1 <= n <= len(lines) and e.get("text_sha256") != sha256_text(lines[n - 1]):
            problems.append("سطر %s: نص السطر في المانيفست مختلف عن الكارت" % n)
    return (not problems), problems, m


def report(ok, problems, manifest, quiet=False):
    """الطباعة في مكان واحد — المسارات اللي بترجع بدري كانت بتخرج بصمت."""
    if quiet:
        return
    if ok:
        n = len((manifest or {}).get("lines") or [])
        print("الصوت موثّق: %d سطر · بصمة النص %s"
              % (n, str((manifest or {}).get("script_sha256", ""))[:12]), flush=True)
        return
    print("GATE: الصوت مش موثّق (%d مشكلة)" % len(problems), flush=True)
    for p in problems[:10]:
        print("  - " + p, flush=True)


def main():
    ap = argparse.ArgumentParser(description="بصمة الصوت: بناء المانيفست والتحقق منه")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--build", metavar="EP", help="مجلد الحلقة — يبني vo/manifest.json")
    g.add_argument("--verify", metavar="EP", help="مجلد الحلقة — يتحقق من المانيفست")
    ap.add_argument("--pattern", default=PATTERN_DEFAULT, help="شكل اسم ملف الصوت")
    ap.add_argument("--force", action="store_true", help="أعد بناء المانيفست الموجود")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.build:
        return build(a.build, a.pattern, a.force)
    ok, problems, m = verify(a.verify)
    report(ok, problems, m, a.quiet)
    return 0 if ok else 4


if __name__ == "__main__":
    sys.exit(main())
