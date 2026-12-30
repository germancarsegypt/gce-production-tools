#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_hook3 — مقياس أول ٣ ثواني: هل في حدث بصري كفاية قبل ما المشاهد يمشي؟

الأرقام اللي بيطلعها:
  ١) عدد الأحداث البصرية في أول ٣ ثواني
     الحدث = قطع (فرق إطار كبير أوي) · تغيير كبير في الإطار · ظهور/تغيّر نص
  ٢) أطول مدة سكون (من غير أي حدث) بالثانية، ومكانها
  ٣) أول كلمة في الصوت: امتى بتبدأ، وفيه صوت في أول ثانية ولا لأ

الحكم: PASS لو الأحداث ≥ ٣ وأطول سكون < ٠٫٨ ث. غير كده FAIL.

    python3 gates/check_hook3.py <ماستر> [ماستر ...]

الحدود مبدئية — بتتعاير على ماسترات مشاهداتها معروفة، ومكتوبة هنا مش في الملفات.
"""
import subprocess
import sys

import numpy as np

FPS = 30
SECS = 3.0
W, H = 160, 90
CUT_TH = 15.0        # فرق متوسط = قطع (القطع الحقيقي بيعدّي ٧٠)
CHANGE_TH = 2.0      # تغيير كبير — الزووم البطيء عندنا ٠٫١٥–٠٫٧
TEXT_TH = 0.010      # تغيّر نسبة نص الكابشن = حدث نص
MIN_EVENTS = 3
MAX_STILL = 0.8
SILENCE_RMS = 180.0


def frames(path, extra=""):
    vf = "fps=%d%s,scale=%d:%d" % (FPS, extra, W, H)
    p = subprocess.run(["ffmpeg", "-v", "error", "-t", "%.2f" % SECS, "-i", path,
                        "-vf", vf, "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                       capture_output=True)
    n = len(p.stdout) // (W * H)
    if n < 2:
        return None
    return np.frombuffer(p.stdout[:n * W * H], dtype=np.uint8).reshape(n, H, W).astype(np.int16)


def caption_ink(path):
    """نسبة النص الأبيض في شريط الكابشن (أعلى ٢٠٪) لكل فريم."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-t", "%.2f" % SECS, "-i", path,
                        "-vf", "fps=%d,crop=iw:ih*0.20:0:0,scale=%d:%d" % (FPS, W, H),
                        "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True)
    n = len(p.stdout) // (W * H)
    if n < 2:
        return None
    a = np.frombuffer(p.stdout[:n * W * H], dtype=np.uint8).reshape(n, H, W)
    return (a > 200).mean(axis=(1, 2))


def audio_onset(path):
    p = subprocess.run(["ffmpeg", "-v", "error", "-t", "%.2f" % SECS, "-i", path,
                        "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True)
    a = np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32)
    if len(a) < 1600:
        return None, None
    win = 1600                                   # ١٠٠ مللي
    rms = np.array([(a[i:i + win] ** 2).mean() ** 0.5 for i in range(0, len(a) - win, win)])
    hit = np.where(rms > SILENCE_RMS)[0]
    onset = float(hit[0] * win / 16000.0) if len(hit) else None
    first_sec = (rms[:10] > SILENCE_RMS).any() if len(rms) else False
    return onset, bool(first_sec)


def measure(path):
    f = frames(path)
    if f is None:
        return None
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))      # فرق بين كل فريم واللي بعده
    ink = caption_ink(path)
    n = len(d)
    ev = np.zeros(n, dtype=bool)
    ev |= d >= CUT_TH
    ev |= d >= CHANGE_TH
    if ink is not None and len(ink) >= 2:
        tch = np.abs(np.diff(ink))
        m = min(len(tch), n)
        ev[:m] |= tch[:m] >= TEXT_TH
    cuts = int((d >= CUT_TH).sum())
    changes = int(((d >= CHANGE_TH) & (d < CUT_TH)).sum())
    texts = 0
    if ink is not None and len(ink) >= 2:
        tch = np.abs(np.diff(ink))
        texts = int((tch >= TEXT_TH).sum())
    # دمج الأحداث المتلاصقة (٣ فريمات) في حدث واحد
    count, i = 0, 0
    while i < len(ev):
        if ev[i]:
            count += 1
            j = i
            while j + 1 < len(ev) and ev[j + 1]:
                j += 1
            i = j + 3
        else:
            i += 1
    # أطول سكون
    best, cur, best_at = 0, 0, 0
    for k, e in enumerate(ev):
        if not e:
            cur += 1
            if cur > best:
                best, best_at = cur, k - cur + 1
        else:
            cur = 0
    still = best / float(FPS)
    onset, first_sec = audio_onset(path)
    return dict(events=count, cuts=cuts, changes=changes, texts=texts,
                still=still, still_from=best_at / float(FPS),
                still_to=(best_at + best) / float(FPS),
                onset=onset, first_sec=first_sec, frames=n)


def main():
    files = sys.argv[1:]
    if not files:
        print("الاستخدام: check_hook3.py <ماستر> [ماستر ...]")
        return 2
    bad = 0
    for p in files:
        r = measure(p)
        name = p.split("/")[-1]
        if r is None:
            print("FAIL %-28s مقدرتش أسحب فريمات" % name)
            bad += 1
            continue
        ok = r["events"] >= MIN_EVENTS and r["still"] < MAX_STILL
        if not ok:
            bad += 1
        onset = "%.2f" % r["onset"] if r["onset"] is not None else "مفيش"
        print("%s %-28s أحداث %2d (قطع %d · تغيير %d · نص %d) · أطول سكون %.2f ث (%.2f–%.2f) · أول كلمة %s · صوت في أول ثانية: %s"
              % ("PASS" if ok else "FAIL", name, r["events"], r["cuts"], r["changes"],
                 r["texts"], r["still"], r["still_from"], r["still_to"], onset,
                 "نعم" if r["first_sec"] else "لأ"))
    print("— مقياس أول ٣ ثواني: %d ملف · %d مشكلة · الحد: %d أحداث على الأقل وسكون < %.1f ث"
          % (len(files), bad, MIN_EVENTS, MAX_STILL))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
