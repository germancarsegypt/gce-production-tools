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

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import handoff  # noqa: E402

PATTERN_DEFAULT = "line_{n:03d}.wav"
MANIFEST = "manifest.json"
VERSION = 1
# الإثبات لازم يكون على نفس البايتات اللي التفريغ سمعها — من غير الثلاثة دول مفيش تبصيم.
BLESS_FIELDS = ("verified_by", "file_sha256", "ts")


def resolve_vo(ep, vo_dir=None):
    """فين ملفات الصوت والمانيفست — مكانين معروفين، ومفيش تخمين تالت.

    `ep/vo/` (مسار الريندر)، أو `ep/` نفسه (مخرجات `vo-shard.yml` بتنزل الـwav
    جوه مجلد الحلقة على طول). الاختيار بيتطبع، عشان اللي بيقرا الرسالة يعرف
    المانيفست اتحفظ فين.
    """
    if vo_dir:
        return vo_dir
    inside = os.path.join(ep, "vo")
    if os.path.isdir(inside) or os.path.exists(os.path.join(inside, MANIFEST)):
        return inside
    return ep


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


def spoken_lines(ep, lines_path=None):
    """السطور المنطوقة بالترتيب.

    الافتراضي: `cards.csv` (sub هو السطر، والعنوان لو مفيش sub).
    ولو `lines_path` موجود: ملف الأسطر اللي الصوت **اتولد منه فعلاً** — وده حال
    `vo-shard.yml`، اللي بيولّد من `lines_vo.txt` ومجرد ما بيوصل عند cards.csv.
    الترقيم واحد في الحالتين لأن `lines_io.read_lines` هي اللي بترقّم.
    """
    if lines_path:
        try:
            import lines_io
            lines = lines_io.read_lines(lines_path)
        except Exception as e:  # noqa: BLE001
            return None, "مش قادر أقرا ملف الأسطر %s: %s" % (lines_path, e)
        if not lines:
            return None, "ملف الأسطر فاضي: %s" % lines_path
        return lines, None
    # المصدر الافتراضي: lines.txt (السكربت) — هو اللي render30 وwer.py بيحكموا
    # عليه. cards.csv مصدر تاني للحقيقة، ولما الاتنين اختلفوا (test1: سطر واحد
    # قصاد كارتّين) المانيفست «عدّى» وهو بيتكلم عن نص تاني. (٣٠ ديسمبر)
    lt = os.path.join(ep, "lines.txt")
    if os.path.exists(lt):
        try:
            import lines_io
            lines = lines_io.read_lines(lt)
        except Exception as e:  # noqa: BLE001
            return None, "مش قادر أقرا lines.txt: %s" % e
        if lines:
            return lines, None
    cards = os.path.join(ep, "cards.csv")
    if not os.path.exists(cards):
        return None, "مفيش lines.txt ولا cards.csv في %s" % ep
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


def text_source(ep, lines_path=None):
    """(lines, err, src) — المصدر بيتكتب في المانيفست، فالتحقق بيمشي على نفس المصدر.

    من غير كده: مانيفست اتبنى من ملف الأسطر بيتحقق منه بـcards.csv — بصمتين
    لنفس الحلقة، وواحدة منهم غلط.
    """
    if lines_path:
        lines, err = spoken_lines(ep, lines_path)
        return lines, err, {"kind": "lines", "path": lines_path}
    lt = os.path.join(ep, "lines.txt")
    if os.path.exists(lt):
        lines, err = spoken_lines(ep)
        return lines, err, {"kind": "lines", "path": lt}
    lines, err = spoken_lines(ep)
    return lines, err, {"kind": "cards", "path": os.path.join(ep, "cards.csv")}


def script_hash(ep, lines_path=None):
    lines, err = spoken_lines(ep, lines_path)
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


def build(ep, pattern=PATTERN_DEFAULT, force=False, lines_path=None, vo_dir=None):
    sh, lines, err = script_hash(ep, lines_path)
    if err:
        print("مش قادر أبني المانيفست: %s" % err, file=sys.stderr)
        return 2
    vo = resolve_vo(ep, vo_dir)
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
            "source": text_source(ep, lines_path)[2],
            "script_sha256": sh, "lines": entries}
    os.makedirs(vo, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("اتبنى: %s · %d سطر · بصمة النص %s" % (path, len(entries), sh[:12]))
    return 0


def verify(ep, lines_path=None):
    """بيرجّع (ok, problems[], manifest) — والمشاكل بصيغة مفهومة مش exception."""
    vo = resolve_vo(ep)
    path = os.path.join(vo, MANIFEST)
    problems = []
    if not os.path.exists(path):
        problems.append("مفيش manifest.json في %s — الصوت مش موثّق، ومفيش طريقة أتأكد "
                        "إنه بتاع الحلقة دي. ابنيه: python3 tools/vo_manifest.py --build %s"
                        % (vo, ep))
        return False, problems, None
    try:
        m = json.load(open(path, encoding="utf-8"))
    except Exception as e:
        problems.append("vo/manifest.json مش مقروء: %s" % e)
        return False, problems, None
    src = m.get("source") or {"kind": "cards", "path": os.path.join(ep, "cards.csv")}
    # المانيفست لازم يكون مبني من **نفس** المصدر الحالي. مانيفست من cards.csv
    # قصاد سكربت في lines.txt = بصمتين لنفس الحلقة، وواحدة منهم غلط.
    cur = text_source(ep, lines_path)[2]
    # الحالة اللي اتقفلت: مانيفست من cards.csv والسكربت بقى في lines.txt — يعني
    # البوابة بتحكم على نص غير اللي بيتقال. مانيفست من ملف أسطر تاني (vo-shard)
    # مش نفس الحالة، وسايبينه للبصمة.
    if src.get("kind") == "cards" and cur.get("kind") == "lines":
        problems.append("المانيفست اتبنى من %s والسكربت الحالي من %s — أعد بناءه "
                        "(vo_manifest.py --build --force)" % (src.get("kind"), cur.get("kind")))
        return False, problems, m
    if lines_path and lines_path != src.get("path"):
        problems.append("المصدر مختلف عن اللي المانيفست اتبنى منه (%s مقابل %s)"
                        % (lines_path, src.get("path")))
        return False, problems, m
    sh, lines, err = script_hash(ep, src.get("path") if src.get("kind") == "lines" else None)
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


def _load(ep, vo_dir=None):
    vo = resolve_vo(ep, vo_dir)
    path = os.path.join(vo, MANIFEST)
    if not os.path.exists(path):
        return None, "مفيش manifest.json في %s — مفيش حاجة أبصمها" % vo
    try:
        return json.load(open(path, encoding="utf-8")), None
    except Exception as e:  # noqa: BLE001
        return None, "vo/manifest.json مش مقروء: %s" % e


def rebless(ep, line, proof):
    """يحدّث بصمة **سطر واحد** بعد إعادة توليد — بإثبات إن الصوت الجديد اتفرّغ وطابق نصه.

    **العيب اللي بيقفله:** `verify` بيقفل الريندر لما ملف صوت يتغيّر. وده صح، بس
    إعادة التوليد بتحصل **جوه** فحص الصوت نفسه (`voice_qc --regen-cmd`)، فالسطر
    اللي اتصلّح بيفضل «مش موثّق» والطريق الوحيد كان `--force` — اللي بيبصم **كل**
    السطور من غير أي إثبات إنهم اتفرّغوا. يعني الإصلاح كان بيفتح البوابة كلها.

    التبصيم هنا محتاج إثبات من طرف تالت (التفريغ) على **نفس البايتات**:
    `proof.file_sha256` لازم يطابق الملف اللي على القرص دلوقتي، وإلا مرفوض.

    بيرجّع (ok, err) — والرسالة بتقول إيه وفين.
    """
    m, err = _load(ep)
    if err:
        return False, err
    src = m.get("source") or {}
    lines, lerr = spoken_lines(ep, src.get("path") if src.get("kind") == "lines" else None)
    if lerr:
        return False, lerr
    if not (1 <= int(line) <= len(lines)):
        return False, "سطر %s مش موجود (الكروت فيها %d سطر)" % (line, len(lines))
    entry = None
    for e in m.get("lines") or []:
        if int(e.get("n") or 0) == int(line):
            entry = e
            break
    if entry is None:
        return False, "سطر %s مش في المانيفست" % line
    missing = [k for k in BLESS_FIELDS if not (proof or {}).get(k)]
    if missing:
        return False, "الإثبات ناقص: %s" % "، ".join(missing)
    vo = resolve_vo(ep)
    name = entry.get("file") or ""
    p = os.path.join(vo, name)
    if not name or not os.path.exists(p):
        return False, "ملف السطر %s مش موجود: %r" % (line, name)
    cur = sha256_file(p)
    if cur != proof["file_sha256"]:
        return False, ("الإثبات على بايتات تانية (الإثبات %s… والملف على القرص %s…) — "
                       "مفيش تبصيم على صوت مش هو اللي اتفرّغ"
                       % (str(proof["file_sha256"])[:12], cur[:12]))
    if entry.get("text_sha256") != sha256_text(lines[int(line) - 1]):
        return False, "نص السطر %s اتغيّر بعد المانيفست — الصوت مش بتاع النص ده" % line
    d = probe_dur(p)
    if d is None:
        return False, "مش قادر أقرا مدة %s" % p
    old = entry.get("sha256") or ""
    if old == cur:
        print("سطر %s موثّق أصلاً — البصمة زي ما هي، مفيش حاجة تتبصم" % line, flush=True)
        return True, ""
    entry["sha256"] = cur
    entry["dur"] = d
    entry["blessed"] = {"verified_by": str(proof["verified_by"]), "ts": str(proof["ts"]),
                        "similarity": proof.get("similarity"),
                        "note": str(proof.get("note") or "")[:200]}
    path = os.path.join(vo, MANIFEST)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    # الكتابة بتتقري تاني: مانيفست مش متقرّي = بصمة ضايعة (RULES 32)
    back, berr = _load(ep)
    if berr:
        return False, "المانيفست مش مقروء بعد الكتابة: %s" % berr
    got = [e for e in (back.get("lines") or []) if int(e.get("n") or 0) == int(line)]
    if not got or got[0].get("sha256") != cur:
        return False, "الكتابة ما ثبتتش — البصمة على القرص مش اللي كتبتها"
    print("تبصم سطر %s: %s… → %s… · إثبات: %s · تشابه %s"
          % (line, old[:12] or "(جديد)", cur[:12], proof["verified_by"],
             ("%.3f" % float(proof["similarity"])) if proof.get("similarity") is not None else "—"),
          flush=True)
    return True, ""


def report(ok, problems, manifest, quiet=False):
    """الطباعة في مكان واحد — المسارات اللي بترجع بدري كانت بتخرج بصمت."""
    if quiet:
        return
    if ok:
        entries = (manifest or {}).get("lines") or []
        n = len(entries)
        b = sum(1 for e in entries if e.get("blessed"))
        print("الصوت موثّق: %d سطر · بصمة النص %s%s"
              % (n, str((manifest or {}).get("script_sha256", ""))[:12],
                 (" · %d متبصم بإثبات تفريغ" % b) if b else ""), flush=True)
        return
    print("GATE: الصوت مش موثّق (%d مشكلة)" % len(problems), flush=True)
    for p in problems[:10]:
        print("  - " + p, flush=True)


def main():
    ap = argparse.ArgumentParser(description="بصمة الصوت: بناء المانيفست والتحقق منه")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--build", metavar="EP", help="مجلد الحلقة — يبني vo/manifest.json")
    g.add_argument("--verify", metavar="EP", help="مجلد الحلقة — يتحقق من المانيفست")
    g.add_argument("--rebless", metavar="EP",
                   help="مجلد الحلقة — يبصم سطر واحد بعد إعادة توليده (محتاج --line و--proof)")
    ap.add_argument("--pattern", default=PATTERN_DEFAULT, help="شكل اسم ملف الصوت")
    ap.add_argument("--lines", default="",
                    help="ملف الأسطر اللي الصوت اتولد منه (لو الصوت مش من cards.csv)")
    ap.add_argument("--force", action="store_true", help="أعد بناء المانيفست الموجود")
    ap.add_argument("--line", type=int, default=0, help="رقم السطر مع --rebless")
    ap.add_argument("--proof", default="", help="ملف JSON فيه إثبات التفريغ (verified_by/file_sha256/ts)")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.build:
        rc = build(a.build, a.pattern, a.force, a.lines or None)
        handoff.emit_gate('vo', {'manifest_built': rc == 0}, 1.0, artifact=a.build,
                          reasons=[] if rc == 0 else ['بناء المانيفست رجع %s' % rc])
        return rc
    if a.rebless:
        if not a.line or not a.proof:
            print("--rebless محتاج --line و--proof", file=sys.stderr)
            return 2
        try:
            proof = json.load(open(a.proof, encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print("الإثبات مش مقروء: %s" % e, file=sys.stderr)
            return 2
        ok_b, err_b = rebless(a.rebless, a.line, proof)
        if not ok_b:
            print("GATE: مفيش تبصيم — %s" % err_b, flush=True)
            return 4
        return 0
    ok, problems, m = verify(a.verify, a.lines or None)
    report(ok, problems, m, a.quiet)
    handoff.emit_gate('vo', {'manifest_verified': ok}, 1.0,
                      artifact=a.verify, reasons=list(problems or [])[:10])
    return 0 if ok else 4


if __name__ == "__main__":
    sys.exit(main())
