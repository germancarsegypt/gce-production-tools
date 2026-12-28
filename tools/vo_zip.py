#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""زيب الصوت ومعاه مانيفست اتكتب وقت التوليد — التحقق قبل أي استخدام.

**ليه ده أهم من المانيفست اللي بنكتبه إحنا:** المانيفست اللي بيتكتب **بعد** التوليد
بيختم اللي في المجلد، مش اللي اتولد. لو الصوت اتنقل بالنسخ، بيبقى سليم على
الملف الغلط. المانيفست اللي بيتكتب **مع** التوليد بيثبت إن الملفات دي هي اللي
اتولدت للحلقة دي، في اللحظة دي.

**وقاعدة البوابة:** لو المانيفست مش موجود، **مش بتعدّي**. بوابة بتعدّي لما
المعلومة ناقصة مش بوابة.

    python3 tools/vo_zip.py --zip ep22.zip
    python3 tools/vo_zip.py --dir out/ep22

بيرجّع: ٠ تمام · ٣ مش مطابق · ٤ مفيش مانيفست · ٢ استخدام غلط.
"""
import argparse
import csv
import hashlib
import io
import os
import sys
import zipfile

MANIFEST_NAMES = ("MANIFEST.tsv", "manifest.tsv", "MANIFEST.TXT", "manifest.txt",
                  "MANIFEST.csv", "manifest.csv")

# الأعمدة بأسماء محتملة — الشكل النهائي عند خط الإنتاج لسه ما وصلنيش،
# فالقراءة بالاسم مش بالموضع. عمود مش معروف = رسالة فيها الهيدر الحقيقي.
COLS = {
    "n": ("line", "n", "no", "idx", "index", "سطر", "السطر", "رقم"),
    "file": ("file", "name", "filename", "wav", "ملف", "الملف", "اسم الملف"),
    "md5": ("md5", "hash", "sha256", "sha", "checksum", "بصمة", "البصمة"),
    "size": ("size", "bytes", "byte_size", "حجم", "الحجم"),
    "dur": ("dur", "dur_s", "duration", "duration_s", "مدة", "المدة"),
    "text": ("text", "line_text", "script", "نص", "النص", "السطر النص"),
}


def md5_file(path, chunk=1 << 20):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def read_members(zip_path=None, dir_path=None):
    """(اسم الملف → بايتات) + (اسم الملف → مسار محلي لو dir)."""
    if zip_path:
        z = zipfile.ZipFile(zip_path)
        return {i.filename: z.read(i.filename) for i in z.infolist() if not i.is_dir()}, None
    out = {}
    for name in sorted(os.listdir(dir_path)):
        p = os.path.join(dir_path, name)
        if os.path.isfile(p):
            out[name] = open(p, "rb").read()
    return out, dir_path


def find_manifest(names):
    for want in MANIFEST_NAMES:
        for n in names:
            if os.path.basename(n) == want:
                return n
    return None


def map_header(header):
    """بيرجّع {دور: رقم العمود} من الهيدر، ورسالة لو فيه عمود مش معروف."""
    idx = {}
    unknown = []
    low = [h.strip().lower() for h in header]
    for role, aliases in COLS.items():
        for i, h in enumerate(low):
            if h in aliases:
                idx[role] = i
                break
    known = set(idx.values())
    for i, h in enumerate(header):
        if i not in known and h.strip():
            unknown.append(h.strip())
    return idx, unknown


def verify(zip_path=None, dir_path=None, quiet=False):
    files, _ = read_members(zip_path, dir_path)
    man_name = find_manifest(list(files))
    if not man_name:
        return False, ["مفيش مانيفست في الزيب (%s) — مينفعش أتحقق إن الصوت ده بتاع "
                       "الحلقة دي. البوابة مش بتعدّي على معلومة ناقصة."
                       % " / ".join(MANIFEST_NAMES[:3])], {}
    raw = files[man_name].decode("utf-8-sig", "replace")
    rows = list(csv.reader(io.StringIO(raw), delimiter="\t"))
    if not rows:
        return False, ["المانيفست فاضي"], {}
    header, body = rows[0], [r for r in rows[1:] if any(c.strip() for c in r)]
    # سطور الكومنت بعد الجدول (# episode · # files · # total_duration_s) مش بيانات.
    # قبل كده كانت بتتقري كصفوف، والعمود الغلط بياخد مكان «file» فتطلع «ep22 مذكور
    # ومش في الزيب». الكومنت بيتشال بالبادئة، والصفوف اللي أول خلية فيها # كمان.
    body = [r for r in body if not (r and r[0].strip().startswith("#"))]
    idx, unknown = map_header(header)
    problems = []
    if "file" not in idx or "md5" not in idx:
        problems.append("هيدر المانيفست مش مفهوم — لازم عمود ملف وعمود بصمة على الأقل. "
                        "الهيدر اللي وصلني: %s" % " | ".join(header))
        return False, problems, {"header": header}
    if unknown:
        problems.append("أعمدة مش معروفة (اتخطّت): %s" % " | ".join(unknown))

    wavs = {os.path.basename(n): n for n in files if n.lower().endswith(".wav")}
    listed = set()
    seen = {}
    for r in body:
        def cell(role):
            i = idx.get(role)
            return (r[i].strip() if i is not None and i < len(r) else "")
        name = os.path.basename(cell("file"))
        if not name:
            continue
        listed.add(name)
        if name not in wavs:
            problems.append("%s مذكور في المانيفست ومش في الزيب" % name)
            continue
        want = cell("md5").lower()
        got = md5_file_path = None
        data = files[wavs[name]]
        got = hashlib.md5(data).hexdigest()
        if want and got != want:
            problems.append("%s: البصمة مختلفة عن المانيفست (%s ≠ %s)" % (name, got[:12], want[:12]))
        size = cell("size")
        if size.isdigit() and int(size) != len(data):
            problems.append("%s: الحجم مختلف (%d ≠ %s)" % (name, len(data), size))
        if want:
            seen.setdefault(want, []).append(name)
    extra = sorted(set(wavs) - listed)
    if extra:
        problems.append("%d ملف في الزيب مش في المانيفست: %s" % (len(extra), " · ".join(extra[:5])))
    dupes = {h: ns for h, ns in seen.items() if len(ns) > 1}
    for h, ns in dupes.items():
        problems.append("بصمة مكررة جوه الحلقة (%s): %s — نفس الملف مرتين" % (h[:12], " · ".join(ns)))
    if not quiet and not problems:
        print("الزيب مطابق لمانيفست التوليد: %d ملف · بصمات فريدة %d" % (len(listed), len(seen)))
    return (not problems), problems, {"files": len(listed), "header": header}


def main():
    ap = argparse.ArgumentParser(description="تحقق زيب الصوت من مانيفست التوليد")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--zip", help="ملف زيب الصوت")
    g.add_argument("--dir", help="مجلد الصوت (مفكوك)")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.zip and not os.path.exists(a.zip):
        sys.stderr.write("مفيش زيب بالمسار ده: %s\n" % a.zip)
        return 2
    if a.dir and not os.path.isdir(a.dir):
        sys.stderr.write("مفيش مجلد بالمسار ده: %s\n" % a.dir)
        return 2
    ok, problems, _ = verify(a.zip, a.dir, a.quiet)
    if ok:
        return 0
    print("GATE: الصوت مش متحقق (%d مشكلة)" % len(problems))
    for p in problems[:12]:
        print("  - " + p)
    return 3 if any("مفيش مانيفست" not in p for p in problems) else 4


if __name__ == "__main__":
    sys.exit(main())
