#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
صوت الحلقة — الخطوة اللي بتتحوّل لكلام.

الترتيب (وبيتنفّذ لوحده من غير تدخّل):
  ١. Edge TTS بصوت مصري (ar-EG) — مجاني، بلا مفتاح، ومقاس على القناة.
  ٢. لو Edge فشل أو اتحظر: الـworker على Cloudflare بيولّد بنفس النص (Gemini TTS)
     — والـworker نفسه بيكمّل على gtts لو Gemini وقع.
  ٣. لو الاتنين فشلوا: السكربت بيخرج بكود ٢ وبيكتب الإيصال بالسبب.

الاستخدام:
  python3 voice/tts.py --text "الطلمبة بتخر زيت" --out vo/line_001.mp3
  python3 voice/tts.py --text-file lines.txt --out-dir vo/
  python3 voice/tts.py --text "..." --out x.mp3 --force-fail-edge   # إثبات الـfallback

المتغيرات:
  GCE_ROUTER_URL    مطلوب — لينك الـworker (repo variable بنفس الاسم)
  GCE_ROUTER_TOKEN  التوكن التشغيلي (بيتقرا من البيئة، مش من ملف ولا من الكود)
  GCE_VOICE         افتراضي ar-EG-ShakirNeural   (البديل النسائي: ar-EG-SalmaNeural)
  GCE_RATE          افتراضي +0%   (القناة بتستخدم إيقاع أسرع شوية)
"""
import argparse
import asyncio
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

WORKER = os.environ.get("GCE_ROUTER_URL", "").rstrip("/")
if not WORKER:
    raise SystemExit("GCE_ROUTER_URL مش متظبّط — ظبّطه في الـrepo variable (Settings → Secrets and variables → Actions → Variables) أو في البيئة.")
TOKEN = os.environ.get("GCE_ROUTER_TOKEN", "")
VOICE = os.environ.get("GCE_VOICE", "ar-EG-ShakirNeural")
RATE = os.environ.get("GCE_RATE", "+0%")


def duration_of(path: str) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path],
            capture_output=True, text=True, timeout=30,
        )
        return round(float(out.stdout.strip()), 3)
    except Exception:
        return 0.0


async def _edge_async(text: str, out: str, voice: str, rate: str) -> None:
    import edge_tts  # بيتركّب: pip install edge-tts

    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(out)


def edge_tts_line(text: str, out: str, voice: str = VOICE, rate: str = RATE) -> None:
    asyncio.run(_edge_async(text, out, voice, rate))
    if not os.path.exists(out) or os.path.getsize(out) < 1000:
        raise RuntimeError("edge: الملف الناتج صغير أو مش موجود")


def worker_tts_line(text: str, out: str) -> dict:
    """بينادي الـworker على /step tts — والـworker بيعمل الـfallback الداخلي لوحده."""
    if not TOKEN:
        raise RuntimeError("GCE_ROUTER_TOKEN مش مضبوط")
    body = json.dumps({"step": "tts", "input": {"text": text}}).encode("utf-8")
    req = urllib.request.Request(
        WORKER + "/step",
        data=body,
        headers={"content-type": "application/json", "authorization": "Bearer " + TOKEN,
                 "user-agent": "gce-orchestrator/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        audio = r.read()
        provider = r.headers.get("x-gce-provider", "?")
        tried = r.headers.get("x-gce-tried", "[]")
        fallback = r.headers.get("x-gce-fallback", "false")
        ctype = (r.headers.get("content-type") or "").lower()
    if len(audio) < 1000:
        raise RuntimeError("الworker رجّع صوت صغير")
    # الامتداد يتبع النوع اللي رجع فعلًا: Gemini بيرجّع wav، gtts بيرجّع mp3.
    actual = out
    if "wav" in ctype and out.lower().endswith(".mp3"):
        actual = out[:-4] + ".wav"
    with open(actual, "wb") as f:
        f.write(audio)
    return {"provider": provider, "worker_fallback": fallback == "true",
            "worker_tried": tried, "out": actual, "content_type": ctype}


def main() -> int:
    ap = argparse.ArgumentParser(description="صوت الحلقة: Edge وإلا الـworker")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--text")
    g.add_argument("--text-file")
    ap.add_argument("--out")
    ap.add_argument("--out-dir", default="vo")
    ap.add_argument("--voice", default=VOICE)
    ap.add_argument("--rate", default=RATE)
    ap.add_argument("--force-fail-edge", action="store_true",
                    help="يعدّي على Edge بالقصد — لإثبات إن البديل بيشتغل")
    ap.add_argument("--receipt", default=None, help="مسار إيصال JSON")
    args = ap.parse_args()

    if args.text:
        lines = [args.text.strip()]
        targets = [args.out or os.path.join(args.out_dir, "line_001.mp3")]
    else:
        with open(args.text_file, encoding="utf-8") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
        os.makedirs(args.out_dir, exist_ok=True)
        targets = [os.path.join(args.out_dir, f"line_{i:03d}.mp3") for i in range(1, len(lines) + 1)]

    receipts = []
    failed = 0
    for i, (line, out) in enumerate(zip(lines, targets), start=1):
        os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
        rec = {"n": i, "out": out, "chars": len(line), "tried": []}
        provider = None
        if not args.force_fail_edge:
            for attempt in (1, 2):
                try:
                    edge_tts_line(line, out, args.voice, args.rate)
                    provider = "edge"
                    rec["voice"] = args.voice
                    break
                except Exception as e:  # noqa: BLE001
                    rec["tried"].append({"provider": "edge", "attempt": attempt, "error": str(e)[:200]})
        else:
            rec["tried"].append({"provider": "edge", "status": "forced_fail"})

        if provider is None:
            try:
                w = worker_tts_line(line, out)
                provider = w["provider"]
                out = w["out"]
                rec["out"] = out
                rec["content_type"] = w["content_type"]
                rec["worker_fallback"] = w["worker_fallback"]
                rec["worker_tried"] = w["worker_tried"]
            except Exception as e:  # noqa: BLE001
                rec["tried"].append({"provider": "worker", "error": str(e)[:200]})
                rec["status"] = "failed"
                receipts.append(rec)
                failed += 1
                print(json.dumps(rec, ensure_ascii=False), file=sys.stderr)
                continue

        rec.update({"provider": provider, "status": "ok", "bytes": os.path.getsize(out),
                    "duration_s": duration_of(out)})
        receipts.append(rec)
        print(json.dumps(rec, ensure_ascii=False))

    if args.receipt:
        with open(args.receipt, "w", encoding="utf-8") as f:
            json.dump(receipts, f, ensure_ascii=False, indent=2)

    return 0 if failed == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
