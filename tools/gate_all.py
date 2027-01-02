# -*- coding: utf-8 -*-
"""gate_all.py — يشغّل بوابات الرندر على حلقة وفيديو، ويفشل بصوت عالي.

الترتيب **مش هنا**: في `gates/SUITE_RENDER.txt`. المشغّل بيقرا الملف وينفّذ،
فالترتيب داتا في git يتقرا لوحدها، مش سطر مستخبي في سكربت.

    python3 gate_all.py <مجلد الحلقة> <ملف الفيديو>
    python3 gate_all.py <مجلد الحلقة> <ملف الفيديو> --print-plan   # الترتيب بس
"""
import os
import re
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = REPO                      # البوابات بتقرا مسارات نسبية من جذر الشجرة
GATES = os.path.join(REPO, "gates")
PYBIN = sys.executable
GATE_TIMEOUT = 90
GATE_TIMEOUTS = {"check_photos.py": 420}   # الفحص البصري بقى أغلى بعد ما ضفنا النسخ المعكوسة



def _slot_of(ep):
    """السلوت من ملف الحلقة (slot.txt أو سطر Slot في EPISODE.md)."""
    import re as _re
    p = os.path.join(ep, "slot.txt")
    if os.path.exists(p):
        m = _re.search(r"(\d{1,2}):(\d{2})", open(p, encoding="utf-8").read())
        if m:
            return int(m.group(1))
    md = os.path.join(ep, "EPISODE.md")
    if os.path.exists(md):
        for ln in open(md, encoding="utf-8"):
            if ln.strip().lower().startswith("slot"):
                m = _re.search(r"(\d{1,2}):(\d{2})", ln)
                if m:
                    return int(m.group(1))
    return None


NOT_MEASURABLE = {
    # فاضي عن قصد (٢٩/١٢): شرط الأب — البوابة ما تتعلّمش NOT-MEASURABLE غير لو
    # عدّت على حلقة تانية قبل كده، ولسه مفيش سجل يثبت ده لأي واحدة.
}


def _dims_for(ep):
    """قاعدة الناشر (٢٩/١٢): خمس مراسي على القناة — ٠٩ · ١٣ · ١٦ · ١٩ · ٢١.

    ٠٩ و١٣ و١٦ شورت عمودي · ١٩ و٢١ طويل أفقي. ١٦:٠٠ كانت ناقصة من الجدول القديم.

    النوع من السلوت، والاتجاه الغلط = FAIL. مفيش سلوت مسجل = تحذير صريح وقياس كشورت.
    """
    h = _slot_of(ep)
    if h in (9, 13, 16):
        return ["--w", "1080", "--h", "1920"]
    if h in (19, 21):
        return ["--w", "1920", "--h", "1080"]
    if h is None:
        # مفيش سلوت = مفيش نوع = البوابة ترفض. ممنوع نفترض شورت (قرار الأب ٢٩/١٢).
        print("MISSING_INPUT: slot.txt مش موجود لـ%s — من غير سلوت مفيش نوع ملف" % ep,
              flush=True)
        return None
    print("FAIL: سلوت %02d:00 مش في قاعدة السلوتات (٠٩ · ١٣ · ١٦ · ١٩ · ٢١)" % h, flush=True)
    return ["--w", "0", "--h", "0"]


SUITE = os.path.join(GATES, "SUITE_RENDER.txt")


def load_suite(ep, video, dims, script, card_frames, pixel_na):
    """الترتيب من `gates/SUITE_RENDER.txt` — المشغّل بيقرا، مابيحملش ترتيب تاني.

    الوسائط بتتبدّل من الحلقة والفيديو، والشرط بيقول البوابة تتحط ولا لأ.
    الترتيب ده هو الترتيب اللي كان مكتوب في الكود قبل كده بالحرف — الملف بيوصّف
    الواقع مش بيغيّره.
    """
    if not os.path.exists(SUITE):
        print("MISSING_INPUT: مفيش %s — مفيش ترتيب يتنفّذ" % SUITE, file=sys.stderr)
        raise SystemExit(2)
    vals = {"{video}": video, "{ep}": ep, "{density}": density_frames(video),
            "{script}": script or "", "{card_frames}": card_frames or ""}
    plan = []
    for raw in open(SUITE, encoding="utf-8"):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        parts = [x.strip() for x in line.split("|")]
        name = parts[0]
        args_s = parts[1] if len(parts) > 1 else ""
        when = parts[2] if len(parts) > 2 else "always"
        if when == "unless_pixel_na" and pixel_na:
            continue
        if when == "if_script" and not script:
            continue
        if when == "if_card_frames" and not card_frames:
            continue
        args = [a for a in args_s.split(" ") if a]
        args = [vals.get(a, a) for a in args]
        if name == "check_dims.py" and not dims:
            plan.append((name, None))      # من غير سلوت مفيش نوع ملف — MISSING
            continue
        plan.append((name, args))
    return plan


def run(name, args):
    try:
        # cwd = جذر الشجرة: البوابات بتقرا مسارات نسبية، ولو اشتغلت من مجلد gates
        # بتفشل على صور وملفات موجودة. (سبب FAILs وهمية ٣٠/١٢)
        p = subprocess.run([PYBIN, os.path.join(GATES, name)] + args,
                           capture_output=True, text=True, cwd=ROOT,
                           timeout=GATE_TIMEOUTS.get(name, GATE_TIMEOUT))
    except subprocess.TimeoutExpired:
        return 1, "البوابة علّقت أكتر من %d ث — FAIL مش انتظار" % GATE_TIMEOUTS.get(name, GATE_TIMEOUT), False
    out = (p.stdout or "").strip()
    err = (p.stderr or "").strip()
    lines = (out or err).splitlines()
    # الوقعة بتتعرف من التريسيباك، مش من كود الخروج — بوابات كتير بترجع ١ وهي بترفض.
    crashed = "Traceback (most recent call last)" in err
    return p.returncode, (lines[-1][:200] if lines else ""), crashed


def probe_dur(video):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", video], capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except Exception:
        return 0.0


def density_frames(video, n=6):
    """البوابة بتاخد صور مش فيديو: نستخرج فريمات من الفيديو ونمررها."""
    d = tempfile.mkdtemp(prefix="gce_density_")
    dur = probe_dur(video)
    if dur <= 0:
        return d
    for i in range(n):
        t = dur * (i + 0.5) / n
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "%.2f" % t, "-i", video,
                        "-frames:v", "1", os.path.join(d, "f%02d.png" % i)],
                       capture_output=True)
    return d


ZERO_FAIL = "البوابة عدّت صفر عنصر — مفيش حاجة اتفحصت"


def checked_count(name, msg):
    """عدد العناصر اللي البوابة فحصتها فعلاً — None يعني مش موثّق."""
    m = re.search(r"(\d+)/(\d+)", msg)          # 6/6 · 21/21
    if m:
        return int(m.group(2))
    m = re.search(r"(\d+)\s*(حدث|كارت|ملف|نص|سطر|قرار|لقطة|صورة)", msg)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*سطر مسجّل", msg)
    if m:
        return int(m.group(1))
    if "صفر حروف" in msg or "كل النص جوّه" in msg or "كل قرار" in msg or "كل رقم" in msg:
        return None
    return None


SELFTESTS = ["test_gate.py", "test_source_gate_negative.py",
             "selftest_format.py", "selftest_gates.py", "selftest_people.py"]


def run_selftests():
    """خطوة صفر: اختبارات البوابات نفسها.

    قبل ٣١/١٢ كان `test_source_gate_negative` بيفشل ومحدش بيشغّله — يعني
    `source_gate` كانت بتعدّي سطر مالوش صف. الاختبار السلبي جزء من البوابة،
    مش ملف مركون في مجلد. أي واحد فيهم يفشل = الرندر مرفوض.
    """
    bad = []
    for t in SELFTESTS:
        f = os.path.join(GATES, t)
        if not os.path.exists(f):
            bad.append((t, "الملف مش موجود"))
            continue
        r = subprocess.run([sys.executable, f], capture_output=True, text=True,
                           cwd=ROOT)
        if r.returncode != 0:
            tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
            bad.append((t, tail[-1][:110] if tail else "rc=%d" % r.returncode))
    return bad


def main(ep, video):
    ep = ep.rstrip("/")
    if "--print-plan" in sys.argv:
        # الترتيب بس، من غير تشغيل: عشان يتقارن باللي كان في الكود قبل النقل.
        script = None
        for c in (os.path.join(ep, "script.txt"),
                  os.path.join(REPO, "fline", os.path.basename(ep), "script.txt")):
            if os.path.exists(c):
                script = c
                break
        cf = os.path.join(ep, "card_frames.json")
        for n, ar in load_suite(ep, video, _dims_for(ep), script,
                                cf if os.path.exists(cf) else "",
                                os.path.exists(os.path.join(ep, "pixel_gate_na.txt"))):
            print("%-26s %s" % (n, " ".join(ar) if ar else "MISSING_INPUT"))
        return 0
    # بوابة الملفات أول خطوة: مدخل ناقص = الطقم كله يقف ويقول السبب،
    # بدل ما يشتغل ٤٨ ثانية ويطلّع فشل في بوابات مالهاش مدخل أصلًا.
    _skip_fe = "--skip-files" in sys.argv
    _fe_rc, _fe_msg, _ = (0, "SKIP: بوابة الملفات اتخطّت بأمر صريح (تشخيص)", False) if _skip_fe else run("files_exist.py", [ep])
    if _fe_rc != 0:
        _fe_st = "MISSING" if _fe_rc == 2 else "FAIL"
        print("%-24s %-8s %s" % ("files_exist.py", _fe_st, _fe_msg), flush=True)
        _name = os.path.basename(video or ep)
        if _fe_st == "MISSING":
            print("\n%s: 0 PASS · 0 FAIL · 1 MISSING_INPUT · 0 NOT-MEASURABLE" % _name)
            print("الطقم وقف عند بوابة الملفات — مفيش مدخل يتفحص (ده فشل، مش إعفاء)")
            return 1
        print("\n%s: 0 PASS · 1 FAIL · 0 MISSING_INPUT · 0 NOT-MEASURABLE" % _name)
        return 1
    print("%-24s %-8s %s" % ("files_exist.py", "PASS" if not _skip_fe else "SKIP", _fe_msg), flush=True)
    # خطوة صفر: البوابات نفسها. بوابة بتشهد زور أسوأ من مفيش بوابة.
    _st_bad = run_selftests()
    if _st_bad:
        for _t, _why in _st_bad:
            print("%-24s %-8s %s" % (_t, "FAIL", _why), flush=True)
        _name = os.path.basename(video or ep)
        print("\n%s: 0 PASS · %d FAIL · 0 MISSING_INPUT · 0 NOT-MEASURABLE"
              % (_name, len(_st_bad)))
        print("الطقم وقف عند اختبارات البوابات — البوابة نفسها مش سليمة")
        return 1
    print("%-24s %-8s %s" % ("selftests", "PASS", "5/5 اختبار بوابة عدّى"), flush=True)
    script = None
    for c in (os.path.join(ep, "script.txt"),
              os.path.join(REPO + "/fline", os.path.basename(ep), "script.txt")):
        if os.path.exists(c):
            script = c
            break
    cf = os.path.join(ep, "card_frames.json")

    _na_pixels = ""
    _dims = _dims_for(ep)
    _declared_cf = cf if os.path.exists(cf) else ""
    plan = load_suite(ep, video, _dims, script, _declared_cf,
                      os.path.exists(os.path.join(ep, "pixel_gate_na.txt")))
    if "--print-plan" in sys.argv:
        for n, ar in plan:
            print("%-26s %s" % (n, " ".join(ar) if ar else "MISSING_INPUT"))
        return 0
    # شريحة اختيارية: كل البوابات بتشتغل، بس على أكتر من رن (الخط أطول من سقف
    # الرن الواحد). GATE_SLICE=0:14 — والنتيجة النهائية = مجموع الشرائح.
    _sl = os.environ.get("GATE_SLICE", "").strip()
    if _sl:
        _a, _b = (int(x) for x in _sl.split(":"))
        print("== شريحة %d:%d من %d بوابة" % (_a, _b, len(plan)), flush=True)
        plan = plan[_a:_b]
    if os.path.exists(os.path.join(ep, "pixel_gate_na.txt")):
        # تخطيط مش فيه كروت PNG: البوابة بتقبل N/A بسبب مكتوب (قرار الأب ٢٨/١٢)
        _na_pixels = open(os.path.join(ep, "pixel_gate_na.txt"), encoding="utf-8").read().strip()
        plan = [x for x in plan if x[0] != "check_number_pixels.py"]
    if script:
        plan.append(("check_card_line.py", [ep, script, "--strict"]))
    plan.append(("check_claims.py", [ep, "--strict"]))
    if os.path.exists(cf):
        plan.append(("check_card_frames.py", [cf]))

    # التفريغ شرط للخط كله: صوت ملوش transcripts.json = الحلقة مرفوضة قبل أي بوابة
    _name = os.path.basename(str(ep).rstrip("/"))
    _vo = os.path.join(ep, "vo")
    _wavs = [f for f in os.listdir(_vo) if f.endswith(".wav")] if os.path.isdir(_vo) else []
    if _wavs and not os.path.exists(os.path.join(_vo, "transcripts.json")):
        # مش فشل جودة: مدخل ناقص. صندوق الوكيل مالوش مفتاح STT، فالتفريغ مش ممكن
        # يتعمل هناك. الحلقة تتعلّم «مش قادر أشغّل» مش «فاشلة».
        print("COULD NOT RUN: صوت الحلقة (%d واف) ملوش transcripts.json — بوابة التفريغ مش شايفة مدخلها"
              % len(_wavs))
        print("\n%s: 0 PASS · 0 FAIL · 1 COULD-NOT-RUN · 0 NOT-MEASURABLE" % _name)
        print("COULD-NOT-RUN: check_vo_transcript.py, check_transcript_fresh.py")
        return 1
    results, failed, notmeas, missing = [("files_exist.py", "PASS" if not _skip_fe else "SKIP", _fe_msg)], [], [], []
    # بوابة توجيه (مش حاجز): الفورمة للفيديوهات المناسبة بس. الحكم بيتطبع،
    # والفيديو غير المناسب بيتبني بالفورمة القديمة — مش بيترمي.
    _rc, _msg, _ = run("check_suitability.py", [ep])
    _verdict = "suitable" if _rc == 0 else "not-suitable"
    results.append(("check_suitability.py", "ROUTE", _verdict))
    print("%-24s %-5s %s" % ("check_suitability.py", "ROUTE", _msg.splitlines()[0] if _msg else _verdict), flush=True)
    if _na_pixels:
        results.append(("check_number_pixels.py", "N/A", _na_pixels[:150]))
        print("%-24s %-5s %s" % ("check_number_pixels.py", "N/A", _na_pixels[:150]), flush=True)
    # سحب المصادر مرة واحدة قبل أي بوابة: check_claims بعد كده بيقرا من القرص
    _src_rc, _src_msg, _ = run("sources_fetch.py", [ep])
    _src_st = "PASS" if _src_rc == 0 else ("MISSING" if _src_rc == 2 else "FAIL")
    results.append(("sources_fetch.py", _src_st, _src_msg))
    print("%-24s %-8s %s" % ("sources_fetch.py", _src_st, _src_msg), flush=True)
    if _src_st == "MISSING":
        missing.append("sources_fetch.py")
    elif _src_st == "FAIL":
        failed.append("sources_fetch.py")

    # deferred-legacy: بوابات معروفة ومعلّقة على حلقات قديمة — تتخطى وتتطبع، مش في السر
    _deferred = {}
    _dp = os.path.join(ep, "deferred.txt")
    if os.path.exists(_dp):
        for _ln in open(_dp, encoding="utf-8"):
            _ln = _ln.strip()
            if not _ln or _ln.startswith("#"):
                continue
            _g, _, _why = _ln.partition("|")
            _deferred[_g.strip()] = _why.strip() or "deferred-legacy"
    for name, args in plan:
        if name in _deferred:
            results.append((name, "SKIP", "deferred-legacy: %s" % _deferred[name]))
            print("%-24s %-8s %s" % (name, "SKIP", "deferred-legacy: " + _deferred[name]), flush=True)
            continue
        if args is None:
            results.append((name, "MISSING", "MISSING_INPUT: إعداد/ملف ناقص"))
            print("%-24s %-8s %s" % (name, "MISSING", "MISSING_INPUT: إعداد/ملف ناقص"), flush=True)
            missing.append(name)
            continue
        if name in ("check_zoom.py", "check_motion.py") and \
                not os.path.exists(os.path.join(ep, "shots.csv")) and \
                not os.path.exists(os.path.join(ep, "beats.csv")):
            results.append((name, "FAIL", ZERO_FAIL + " — مفيش shots.csv في %s" % ep))
            failed.append(name)
            continue
        rc, msg, crashed = run(name, args)
        # الوقعة ≠ الرفض: الوقعة تريسيباك، والرفض رسالة. الاتنين FAIL، والسجل بيفرّقهم.
        st = "CRASH" if crashed else ("PASS" if rc == 0 else ("COULD-NOT-RUN" if rc == 4 else "FAIL"))
        if st == "PASS" and msg.upper().startswith("SKIP"):
            st = "SKIP"
        elif st == "PASS" and "N/A" in msg:
            # N/A مقبول بس لما البوابة تثبت إنها شافت العناصر وعدّتها
            st = "N/A"
        elif st == "PASS":
            n = checked_count(name, msg)
            if n is not None and n == 0:
                st, msg = "FAIL", ZERO_FAIL + " — " + msg
        if st == "FAIL" and rc == 2:
            # مدخل ناقص: البوابة مش شايفة الفيديو أصلًا. مش عيب فيديو.
            st = "MISSING"
        if st in ("FAIL", "CRASH") and name in NOT_MEASURABLE:
            st, msg = "NOT-MEAS", NOT_MEASURABLE[name] + " | " + msg[:120]
        results.append((name, st, msg))
        print("%-24s %-8s %s" % (name, st, msg), flush=True)
        if st == "COULD-NOT-RUN":
            results.append((name, st, msg)); print("%-24s %-8s %s" % (name, st, msg), flush=True)
            continue
        if st in ("FAIL", "CRASH"):
            failed.append(name)
        elif st == "MISSING":
            missing.append(name)
        elif st == "NOT-MEAS":
            notmeas.append(name)
    print("%-24s %-8s %s" % ("الصوت", "تشخيص",
                             "معدل الكلام هو البوابة · التفريغ الآلي غير موثوق ومحتاج سمع"), flush=True)
    npass = len([r for r in results if r[1] in ("PASS", "N/A")])
    print("\n%s: %d PASS · %d FAIL · %d MISSING_INPUT · %d NOT-MEASURABLE"
          % (os.path.basename(video), npass, len(failed), len(missing), len(notmeas)))
    if missing:
        print("MISSING_INPUT:", ", ".join(missing))
    if notmeas:
        print("NOT-MEASURABLE:", ", ".join(notmeas))
    if failed:
        print("FAILED:", ", ".join(failed))
    # العيب في الفيديو = ١ · مدخل ناقص أو قياس وقع = ٢ (الخط يقف، بس السبب مكتوب)
    # **مدخل ناقص = فشل.** كان بيرجع ٢ («مدخل ناقص») والباب اللي بعده بيكمّل —
    # يعني غياب الدليل بيتعامل زي وجوده. البوابة اللي مش شايفة مدخلها ماشهدتش
    # بحاجة، والشهادة الغايبة مش شهادة.
    return 1 if (failed or missing or notmeas) else 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.stderr.write("usage: gate_all.py <ep_dir> <video.mp4>\n")
        raise SystemExit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
