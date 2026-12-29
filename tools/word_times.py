#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""توقيت كل كلمة من التفريغ — JSONL: {"w","start","end","conf"}.

**المشكلة اللي بيقفله:** التفريغ بيرجع نص واحد من غير توقيت، فتوزيع الكلمات على
مدة الكلام بالتقدير بيعمل خطأ ±١ ث — وكلمة واحدة بره نافذة الكارت بتوقف كارت
سليم.

**اللي اتقاس على Groq (`whisper-large-v3`):**
- `timestamp_granularities[]=word` → `words: [{"word","start","end"}]` **بلا ثقة**.
- `timestamp_granularities[]=segment` → `segments: [{...,"avg_logprob","no_speech_prob"}]`
  **بلا توقيت كلمة**.
- **الاتنين في نفس النداء مش شغالين**: اللي بيوصل آخر واحد، والتاني بيرجع فاضي
  (اتقاس: words ٩ وsegments ٠، وبعدين العكس). فثقة لكل كلمة = **نداءين**.

    python3 tools/word_times.py --audio line_001.wav --out words.jsonl
    python3 tools/word_times.py --audio ep.wav --conf --out words.jsonl

كود الخروج: ٠ تمام · ٢ مش قادر يشتغل · ٣ الملف الناتج مش سليم.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_qc  # noqa: E402
import wer  # noqa: E402


def _post(granularity, path, model, lang, backend):
    body, ctype = voice_qc._multipart(
        {"model": model, "language": lang, "response_format": "verbose_json",
         "timestamp_granularities[]": granularity, "temperature": 0},
        "file", path, "audio/wav" if path.endswith(".wav") else "audio/mpeg")
    if backend.get("kind") == "router":
        raise RuntimeError("الراوتر مش بيرجّع توقيت كلمة — استخدم مفتاح Groq مباشرة")
    status, raw, _ = voice_qc._post(voice_qc.GROQ_URL, body,
                                    {"authorization": "Bearer " + backend["key"],
                                     "content-type": ctype})
    if status != 200:
        raise RuntimeError("groq %s: %s" % (status, (raw or b"").decode("utf-8", "replace")[:200]))
    return json.loads((raw or b"{}").decode("utf-8", "replace"))


def build_rows(words, segments):
    """كلمات + مقاطع → صفوف. الثقة من مقطع الكلمة (exp(avg_logprob))، وممكن null."""
    out = []
    for w in words:
        txt = (w.get("word") or "").strip()
        if not txt:
            continue
        s, e = float(w.get("start") or 0), float(w.get("end") or 0)
        conf = None
        mid = (s + e) / 2.0
        for seg in segments:
            if float(seg.get("start") or 0) <= mid <= float(seg.get("end") or 0):
                lp = seg.get("avg_logprob")
                if lp is not None:
                    # exp(avg_logprob) = احتمال تقريبي للمقطع كله، مش للكلمة.
                    conf = round(min(1.0, max(0.0, math.exp(float(lp)))), 3)
                break
        out.append({"w": txt, "start": round(s, 2), "end": round(e, 2), "conf": conf})
    return out


def check_rows(rows):
    """(ok, مشاكل[]) — التوقيت متزايد وبداية ≤ نهاية، وفيه كلمات."""
    bad = []
    last = -1.0
    for i, r in enumerate(rows, 1):
        if r["end"] < r["start"]:
            bad.append("كلمة %d: نهاية قبل بداية" % i)
        if r["start"] < last - 0.05:
            bad.append("كلمة %d: التوقيت رجع لورا (%.2f بعد %.2f)" % (i, r["start"], last))
        last = r["end"]
    if not rows:
        bad.append("مفيش كلمات — ملف فاضي أو صوت مش مفهوم")
    return (not bad), bad


def main():
    ap = argparse.ArgumentParser(description="توقيت كل كلمة → JSONL")
    ap.add_argument("--audio", required=True, help="ملف الصوت (wav/mp3)")
    ap.add_argument("--out", default="", help="ملف JSONL (افتراضي: جانب الصوت)")
    ap.add_argument("--model", default=voice_qc.DEFAULT_MODEL)
    ap.add_argument("--lang", default="ar")
    ap.add_argument("--conf", action="store_true",
                    help="نداء تاني للمقاطع عشان الثقة (نداءين بدل واحد)")
    a = ap.parse_args()
    if not os.path.exists(a.audio):
        print("مفيش ملف صوت: %s" % a.audio, file=sys.stderr)
        return 2
    out = a.out or (os.path.splitext(a.audio)[0] + ".words.jsonl")
    try:
        backend = wer.asr_backend()
        j = _post("word", a.audio, a.model, a.lang, backend)
        words = j.get("words") or []
        segments = j.get("segments") or []
        if a.conf:
            j2 = _post("segment", a.audio, a.model, a.lang, backend)
            segments = j2.get("segments") or []
    except RuntimeError as e:
        print("GATE: التفريغ فشل — %s" % str(e)[:300], file=sys.stderr)
        return 2
    rows = build_rows(words, segments)
    ok, bad = check_rows(rows)
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if not ok:
        print("GATE: التوقيت مش سليم (%d مشكلة): %s" % (len(bad), " · ".join(bad[:3])), file=sys.stderr)
        return 3
    dur = float(j.get("duration") or 0)
    print("%s · %d كلمة · %.1f ث · آخر كلمة عند %.2f ث%s"
          % (out, len(rows), dur, rows[-1]["end"] if rows else 0,
             " · الثقة من المقاطع" if a.conf else " · بلا ثقة (--conf لو عايزها)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
