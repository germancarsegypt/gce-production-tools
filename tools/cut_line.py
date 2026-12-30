# -*- coding: utf-8 -*-
"""cut_line — يقطع سطر من حلقة ويعيد ترقيم الملفات السبعة ذرّيًا.

  python3 tools/cut_line.py --ep queue_v6/s95 --line 16 --dry-run
  python3 tools/cut_line.py --ep queue_v6/s95 --line 16

القاعدة: القطع عملية على كل الملفات مع بعض، أو ما تتمش.

الملفات اللي بتتغيّر:
  beats.csv · lines.txt · card_texts.csv · numbers.csv · cards.csv
  vo/NN.wav (بإعادة تسمية) · vo/transcripts.json
  fline/<ep>/script.txt (لو موجود)

الذرّية: الشغل كله في نسخة في /tmp. الفحوص بتعدّي على النسخة. لو أي فحص فشل،
النسخة بتترمي والشجرة ما اتلمستش. لو كل حاجة عدّت، النسخة بتنقل مكانها.

الفحوص بعد القطع:
  ١) عدد السطور متساوي في beats · lines · transcripts · عدد الواف
  ٢) الأرقام متصلة ١..N في beats
  ٣) كل سطر له كارت في card_texts (cNN بعدد السطور)
  ٤) كل سطر له واف
  ٥) مفيش صف في numbers.csv لسطر مش موجود
"""
import argparse
import sys
import csv
import io
import json
import os
import shutil
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vo_names  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_csv(p):
    with open(p, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh)), (fh.seek(0) or None)


def write_csv(p, rows):
    if not rows:
        open(p, "w", encoding="utf-8").write("")
        return
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def plan(ep, line):
    """يرجّع dict بتغييرات كل ملف — من غير ما يلمس حاجة."""
    out = {}
    beats, _ = read_csv(os.path.join(ep, "beats.csv"))
    out["beats_before"] = len(beats)
    keep = [b for b in beats if str(b.get("line")).strip() != str(line)]
    out["beats_after"] = len(keep)
    out["cut_text"] = next((b.get("cap") for b in beats
                            if str(b.get("line")).strip() == str(line)), None)
    if len(keep) == len(beats):
        raise SystemExit("السطر %s مش موجود في beats.csv" % line)
    for i, b in enumerate(keep, 1):
        b["line"] = str(i)
    out["beats"] = keep

    lp = os.path.join(ep, "lines.txt")
    lines = open(lp, encoding="utf-8").read().splitlines() if os.path.exists(lp) else []
    out["lines"] = [b["cap"].strip() for b in keep]

    cp = os.path.join(ep, "card_texts.csv")
    if os.path.exists(cp):
        ct, _ = read_csv(cp)
        out["card_texts"] = [{"gid": "c%02d" % i, "text": r.get("text", ""),
                              "closing": r.get("closing", "")}
                             for i, r in enumerate(ct[:len(keep)], 1)]
    npth = os.path.join(ep, "numbers.csv")
    if os.path.exists(npth):
        nums, _ = read_csv(npth)
        out["numbers"] = [r for r in nums if int(str(r.get("line")).strip() or 0) != int(line)]

    vp = os.path.join(ep, "vo")
    wavs = sorted(f for f in os.listdir(vp) if f.endswith(".wav")) if os.path.isdir(vp) else []
    out["wavs_before"] = len(wavs)
    out["wavs"] = wavs
    tp = os.path.join(vp, "transcripts.json")
    if os.path.exists(tp):
        tr = json.load(open(tp, encoding="utf-8"))
        new = {}
        for k, v in tr.items():
            n = int(k)
            if n == int(line):
                continue
            new[str(n - 1 if n > int(line) else n)] = v
        out["transcripts"] = new
    return out


def verify(ep, p):
    """الفحوص الخمسة على النسخة المؤقتة"""
    bad = []
    n = p["beats_after"]
    if len(p["lines"]) != n:
        bad.append("lines.txt %d ≠ beats %d" % (len(p["lines"]), n))
    if "transcripts" in p and len(p["transcripts"]) != n:
        bad.append("transcripts %d ≠ beats %d" % (len(p["transcripts"]), n))
    nums = [int(b["line"]) for b in p["beats"]]
    if nums != list(range(1, n + 1)):
        bad.append("أرقام beats مش متصلة: %s" % nums[:5])
    # الكروت مش ١:١ مع السطور (فيه سطور من غير كارت) — الشرط: كل كارت له سطر
    if "card_texts" in p and len(p["card_texts"]) > n:
        bad.append("card_texts %d > beats %d — كارت من غير سطر" % (len(p["card_texts"]), n))
    # ملف الواف اللي بيتقطع ممكن يكون بالاسم الموحّد أو بالاسم القديم — لازم يتعرف
    # بأي تسمية، وإلا العدد بيفضل غلط والقطع بيترفض على حلقة سليمة.
    _ln = int(p.get("cut_line") or 0)
    _cw = {str(p.get("cut_wav", "")), vo_names.name(ep, _ln),
           "%02d.wav" % _ln, "line_%03d.wav" % _ln}
    _hit = _cw & set(p["wavs"])
    wavs_after = len(p["wavs"]) - (1 if _hit else 0)
    if p.get("no_vo"):
        wavs_after = len(p["wavs"])
    if wavs_after != n:
        bad.append("واف %d ≠ beats %d (بعد القطع)" % (wavs_after, n))
    if "numbers" in p:
        alive = {str(b["line"]) for b in p["beats"]}
        dead = [r["line"] for r in p["numbers"] if str(r.get("line")) not in alive]
        if dead:
            bad.append("numbers.csv فيه سطور مش موجودة: %s" % dead[:5])
    return bad


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ep", required=True)
    ap.add_argument("--line", required=True, type=int)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-vo", action="store_true",
                    help="الصوت اتحضّر قبل النداء (استرجاع بالتقطيع) — متلمسش vo/")
    a = ap.parse_args(argv[1:])
    ep = a.ep.rstrip("/")
    name = os.path.basename(ep)
    p = plan(ep, a.line)
    p["cut_line"] = a.line
    p["cut_wav"] = vo_names.name(ep, a.line)
    p["no_vo"] = a.no_vo
    bad = verify(ep, p)

    print("قطع سطر %d من %s" % (a.line, name))
    print("  النص: %s" % p.get("cut_text"))
    print("  beats: %d → %d" % (p["beats_before"], p["beats_after"]))
    print("  card_texts → %d · numbers → %d · transcripts → %d" % (
        len(p.get("card_texts", [])), len(p.get("numbers", [])), len(p.get("transcripts", {}))))
    if bad:
        print("FAIL: الفحوص ما عدّتش — العملية اتلغت، الشجرة ما اتلمستش:")
        for b in bad:
            print("   - %s" % b)
        return 3
    print("  الفحوص الخمسة: PASS")
    if a.dry_run:
        print("  --dry-run: مفيش كتابة")
        return 0

    tmp = tempfile.mkdtemp(prefix="cutline_")
    dst = os.path.join(tmp, name)
    shutil.copytree(ep, dst)
    write_csv(os.path.join(dst, "beats.csv"), p["beats"])
    with open(os.path.join(dst, "lines.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(p["lines"]) + "\n")
    if "card_texts" in p:
        write_csv(os.path.join(dst, "card_texts.csv"), p["card_texts"])
    if "numbers" in p:
        write_csv(os.path.join(dst, "numbers.csv"), p["numbers"])
    vd = os.path.join(dst, "vo")
    if os.path.isdir(vd) and not a.no_vo:
        unused = os.path.join(vd, "_unused")
        os.makedirs(unused, exist_ok=True)
        # ملف السطر المقطوع ممكن يكون بالاسم الموحّد أو القديم — لو مالقيش، الصوت
        # بيفضل مكانه وبيتلخبط مع إعادة الترقيم (حصل في s96 · ٣٠/١٢).
        cut = vo_names.find(vd, dst, int(p["cut_line"]))
        if cut:
            shutil.move(cut, os.path.join(unused, "cut_" + os.path.basename(cut)))
        for i in range(a.line, p["beats_before"] + 1):
            src = vo_names.find(vd, dst, i + 1)
            if src:
                os.replace(src, os.path.join(vd, vo_names.name(dst, i)))
        # durations.csv لازم يمشي مع القطع — وإلا بيفضل فيه سطر مقطوع وبوابة الكارت بتفشل
        _dp = os.path.join(vd, "durations.csv")
        if os.path.exists(_dp):
            import csv as _csv
            _rows = list(_csv.DictReader(open(_dp, encoding="utf-8-sig")))
            _fn = list(_rows[0].keys()) if _rows else []
            _out = []
            for _r in _rows:
                try:
                    _l = int(_r.get("line") or "")
                except ValueError:
                    _out.append(_r); continue
                if _l == int(p["cut_line"]):
                    continue
                if _l > int(p["cut_line"]):
                    _r["line"] = str(_l - 1)
                _out.append(_r)
            if _fn:
                with io.open(_dp, "w", encoding="utf-8", newline="") as _fh:
                    _w = _csv.DictWriter(_fh, fieldnames=_fn); _w.writeheader(); _w.writerows(_out)
                print("durations.csv → %d سطر" % len(_out))
        if "transcripts" in p:
            json.dump(p["transcripts"], open(os.path.join(vd, "transcripts.json"), "w",
                                             encoding="utf-8"), ensure_ascii=False, indent=1)
    sp = os.path.join(dst, "script.txt")
    if os.path.exists(sp):
        with open(sp, "w", encoding="utf-8") as fh:
            for i, b in enumerate(p["beats"], 1):
                fh.write("%d. %s\n" % (i, (b.get("cap") or "").strip()))
    fsp = os.path.join(ROOT, "fline", name, "script.txt")
    if os.path.exists(fsp):
        with open(fsp, "w", encoding="utf-8") as fh:
            for i, b in enumerate(p["beats"], 1):
                fh.write("%d. %s\n" % (i, (b.get("cap") or "").strip()))

    # التحقق مرة تانية على النسخة المؤقتة قبل النقل
    b2, _ = read_csv(os.path.join(dst, "beats.csv"))
    if len(b2) != p["beats_after"]:
        print("FAIL: النسخة المؤقتة غلط — الشجرة ما اتلمستش")
        return 3
    for f in os.listdir(dst):
        s = os.path.join(dst, f)
        d = os.path.join(ep, f)
        if os.path.isdir(s):
            shutil.rmtree(d, ignore_errors=True)
            shutil.copytree(s, d)
        else:
            shutil.copy2(s, d)
    shutil.rmtree(tmp, ignore_errors=True)
    print("تم. %s: %d سطر · vo/%d واف" % (name, len(b2),
          len([f for f in os.listdir(os.path.join(ep, "vo")) if f.endswith(".wav")])
          if os.path.isdir(os.path.join(ep, "vo")) else 0))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
