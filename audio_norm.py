# -*- coding: utf-8 -*-
"""تجهيز جهارة الماستر: مرورين + قياس بعد التطبيق + تصحيح لو المرورين سابوا فرق.

ليه مش loudnorm لوحده: loudnorm بمرورين بـlinear=true بيقف عن الهدف لما الذروة
تكون عالية (ساب s95 على −16.2). فبعد المرورين بنقيس الملف الناتج، ولو بعيد عن
الهدف بنطبّق كسب ثابت + ليميتر يحمي الذروة، وبعدها نقيس تاني.

    from audio_norm import normalize, measure
    st = normalize("in.wav", "out.wav")      # None لو فشل
"""
import json
import re
import subprocess

TARGET_I, TARGET_TP, LRA = -14.0, -1.5, 11.0
OK_LO, OK_HI = -15.0, -13.0          # النطاق المقبول لماستر تيك توك
TP_CEIL = -1.0                        # فوق كده = كليب فعلي (المعيار بيقبل −1.2 على الماستر)


def measure(path):
    """(I LUFS, TP dBFS) من ebur128 — على الملف النهائي زي ما هو."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-nostats", "-i", path, "-map", "0:a:0",
                        "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    txt = (r.stderr or "") + (r.stdout or "")
    i = re.findall(r"I:\s*(-?[\d.]+)\s*LUFS", txt)
    p = re.findall(r"Peak:\s*(-?[\d.]+)\s*dBFS", txt)
    if not i or not p:
        return None
    return float(i[-1]), float(p[-1])


def _pass1(in_wav):
    a = "loudnorm=I=%.1f:TP=%.1f:LRA=%.0f:print_format=json" % (TARGET_I, TARGET_TP, LRA)
    r = subprocess.run(["ffmpeg", "-v", "info", "-nostats", "-i", in_wav, "-af", a,
                        "-f", "null", "-"], capture_output=True, text=True)
    txt = (r.stderr or "") + (r.stdout or "")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", txt, re.S)
    if not m:
        return None
    return json.loads(m.group(0))


def normalize(in_wav, out_wav, allow_fix=True, target_tp=None):
    tp_t = TARGET_TP if target_tp is None else float(target_tp)
    d = _pass1(in_wav)
    if not d:
        print("loudnorm: مش لاقي قياس المرور الأول")
        return None
    a2 = ("loudnorm=I=%.1f:TP=%.1f:LRA=%.0f:measured_I=%s:measured_TP=%s:measured_LRA=%s:"
          "measured_thresh=%s:offset=%s:linear=true:print_format=summary"
          % (TARGET_I, tp_t, LRA, d["input_i"], d["input_tp"], d["input_lra"],
             d["input_thresh"], d["target_offset"]))
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", in_wav, "-af", a2,
                        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out_wav],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("loudnorm pass2 فشل:", (r.stderr or "")[-200:])
        return None
    got = measure(out_wav)
    if got is None:
        return None
    i1, tp1 = got
    steps = [("مرورين", i1, tp1)]
    if allow_fix and abs(i1 - TARGET_I) > 0.3:
        gain = TARGET_I - i1
        lim = 10 ** (tp_t / 20.0)
        af = "volume=%.2fdB,alimiter=limit=%.6f:attack=5:release=50" % (gain, lim)
        r2 = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", out_wav, "-af", af,
                             "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out_wav + ".fix.wav"],
                            capture_output=True, text=True)
        if r2.returncode == 0:
            got2 = measure(out_wav + ".fix.wav")
            if got2:
                import os as _os
                _os.replace(out_wav + ".fix.wav", out_wav)
                steps.append(("تصحيح %+.2f dB" % gain, got2[0], got2[1]))
    i, tp = measure(out_wav) or (i1, tp1)
    ok = (OK_LO <= i <= OK_HI) and (tp <= TP_CEIL)
    print("  جهارة: %s · النتيجة I=%.1f LUFS TP=%.1f · النطاق %.0f…%.0f → %s"
          % (" ← ".join("%s(I=%.1f)" % (n, x) for n, x, _ in steps), i, tp, OK_LO, OK_HI,
             "PASS" if ok else "FAIL"))
    if not ok:
        return None
    return {"in_i": d["input_i"], "in_tp": d["input_tp"], "out_i": i, "out_tp": tp, "steps": len(steps)}


if __name__ == "__main__":
    import sys
    st = normalize(sys.argv[1], sys.argv[2])
    sys.exit(0 if st else 1)
