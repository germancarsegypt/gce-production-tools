#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة مطابقة الصوت: كل سطر لازم ياخد واف مدته = dur_s بتاعه.

السبب: ترقيم الواف مش ترتيب السطور. لو الصوت اتجمّع برقم السطر بدل خريطة
السكربت، كل سطر بياخد صوت السطر اللي بعده — **ومجموع المدة يفضل صح**،
فبوابة التزامن ما بتمسكش الغلط.

    python3 gates/check_vo_match.py <ep> [--tol 0.15] [--strict]
"""
import csv
import os
import subprocess
import sys

TOL = 0.15


def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", p], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def script_map(ep):
    name = os.path.basename(ep.rstrip("/"))
    for p in ("/workspace/gce/fline/%s/script.txt" % name, os.path.join(ep, "script.txt")):
        if not os.path.exists(p):
            continue
        out = {}
        for ln in open(p, encoding="utf-8"):
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            parts = ln.split("|")
            if len(parts) >= 3 and parts[0].strip().isdigit():
                out[int(parts[0])] = parts[1].strip()
        if out:
            return out
    return {}


def main():
    ep = sys.argv[1].rstrip("/")
    strict = "--strict" in sys.argv
    tol = TOL
    missing = []
    for i, a in enumerate(sys.argv[1:]):
        if a == "--tol":
            tol = float(sys.argv[2 + i])
    beats = list(csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")))
    vmap = script_map(ep)
    vo_dir = os.path.join(ep, "vo")
    bad, n = [], 0
    for b in beats:
        ln = int(b["line"])
        # المانيفست الأول: هو اللي بيقول الملف الصح، مش اسمه
        _man = {}
        _mp = os.path.join(vo_dir, "manifest.json")
        if os.path.exists(_mp):
            try:
                import json as _j
                _man = {int(x["n"]): x.get("file") for x in _j.load(open(_mp, encoding="utf-8")).get("lines", [])}
            except Exception:
                _man = {}
        name = _man.get(ln) or vmap.get(ln) or ("%02d" % ln)
        cands = [os.path.join(vo_dir, name if name.endswith(".wav") else name + ".wav")]
        cands.append(os.path.join(vo_dir, "%02d.wav" % ln))
        cands.append(os.path.join(vo_dir, "a%03d.wav" % ln))
        _num = "".join(c for c in os.path.basename(ep.rstrip("/")) if c.isdigit())
        cands.append(os.path.join(vo_dir, "ep%s_l%02d.wav" % (_num, ln)))
        cands.append(os.path.join(vo_dir, "%s_l%02d.wav" % (os.path.basename(ep), ln)))
        p = next((c for c in cands if os.path.exists(c)), cands[0])
        n += 1
        if not os.path.exists(p):
            bad.append("سطر %d: الواف %s مش موجود" % (ln, os.path.basename(p)))
            missing.append(os.path.basename(p))
            continue
        d = dur(p)
        want = float(b["dur_s"])
        if d is None or abs(d - want) > tol:
            bad.append("سطر %d: واف %s مدته %s والمتوقع %.2f"
                       % (ln, os.path.basename(p), ("%.2f" % d) if d else "?", want))
    print("== بوابة مطابقة الصوت: %s — %d سطر (خريطة السكربت: %d)" % (ep, n, len(vmap)))
    if missing:
        print("MISSING_INPUT: %d واف مش موجود: %s" % (len(missing), ", ".join(missing[:6])))
        sys.exit(2)
    if bad:
        print("-- %d مشكلة:" % len(bad))
        for x in bad[:10]:
            print("   -", x)
        sys.exit(3)
    else:
        print("-- PASS: كل سطر وافه بمدته الصح")


if __name__ == "__main__":
    main()
