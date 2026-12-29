#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""فحص الصوت بالتفريغ — كل سطر صوت بيتفرّغ ويتقارن بالسكربت قبل الريندر.

    python3 tools/voice_qc.py --lines packs/test41/lines_vo.txt --vo-dir out/ep41 --ep 41 \
        --out out/voice_qc.json

    # معايرة الحد على كليبات معروفة إنها سليمة
    python3 tools/voice_qc.py --lines packs/test41/lines_vo.txt --vo-dir out/ep41 --ep 41 \
        --calibrate

    # مع إعادة توليد تلقائية للسطر اللي بيفشل (مرتين)
    python3 tools/voice_qc.py --lines ... --vo-dir ... --ep 41 \
        --regen-cmd 'python3 orchestrator/voice/tts.py --text "$GCE_QC_TEXT" --out {out}'

قواعد ثابتة (من صاحب الشغل، ٢٤ ديسمبر):
- التفريغ بـ whisper-large-v3 على Groq، language=ar.
- **السكربت مش بيتبعت للموديل.** الطلب فيه الصوت بس. مفيش prompt ولا hint ولا كلمة متوقعة،
  عشان الموديل ما يكتبش المتوقع ويخبّي الغلط. مفيش خيار في السكربت يبعت النص.
- النصين بيتوحّدوا قبل المقارنة: التشكيل والترقيم بيتشالوا، (أ إ آ) → ا، (ى) → ي، (ة) → ه،
  والأرقام العربية والفارسية → أرقام لاتينية. المسافات بتتشال كمان عشان تقسيم الكلمات
  عند التفريغ بيختلف عن السكربت.
- المقارنة حرف بحرف (Levenshtein) لأن إملاء العامية بيختلف.
- أكواد الموديلات وأرقام القطع بتتفحص لوحدها ومطلوب تطابق كامل.
- السطر اللي بيفشل بيتولّد مرتين كمان، وبعدها بيتعلّم للمراجعة اليدوية.
- ~٣ ثواني بين كل طلب (الحد المجاني: ٢٠٠٠ في اليوم و٢٠ في الدقيقة).

المتغيرات:
  GROQ_API_KEY        تفريغ مباشر على Groq (بيستخدمه لو موجود)
  GCE_ROUTER_URL      لينك الـworker (بديل من غير مفتاح في الـrunner)
  GCE_ROUTER_TOKEN    توكن الـworker
  GROQ_MODEL          افتراضي whisper-large-v3

عقد الخروج: 0 كله عدّى · 3 فيه سطر محتاج مراجعة يدوية · 1 خطأ في التشغيل (مفتاح، شبكة، ملفات).
"""
import argparse
import base64
import hashlib
import json
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lines_io  # noqa: E402
import providers  # noqa: E402
import shlex
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
DEFAULT_MODEL = os.environ.get("GROQ_MODEL", "whisper-large-v3")
DEFAULT_LANG = "ar"
# الحد المتظبّط على ٤١ كليب حقيقي (ep41): ٨٥٪ كان بيحجب كليب سليم، فبقى ٨١٪ — الشرح في README-voice-qc.md
DEFAULT_THRESHOLD = 0.81
DEFAULT_INTERVAL = 3.0
# موديل تاني بيتفرّغ بيه السطر الفاشل قبل ما يتعلّم — بيثبت هالوسينيشن، مش بيدّي نجاح
DEFAULT_TIEBREAK = "whisper-large-v3-turbo"

# التشكيل والتطويل
DIAC = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
AR_DIGITS = {ord(c): ord("0") + i for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}
FA_DIGITS = {ord(c): ord("0") + i for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")}
# كود موديل أو رقم قطعة: حروف لاتينية + أرقام، أو رقم طويل، أو رقم بفاصلة عشرية
CODE_RE = re.compile(
    r"(?<![A-Za-z0-9])("
    r"[A-Za-z]{1,4}[- ]?\d{2,5}(?:[./]\d{1,2})?"   # W205 · M274 · A 000 420 02 20 → أول جزء
    r"|\d{3,}(?:[./]\d{1,2})?"                       # 229.5 · 000420
    r")(?![A-Za-z0-9])"
)


# ---------- توحيد النص ----------
def normalize(text: str) -> str:
    """توحيد للمقارنة: تشكيل وترقيم ومسافات بره، أ إ آ → ا، ى → ي، ة → ه، أرقام → لاتينية."""
    s = unicodedata.normalize("NFKC", text)
    s = DIAC.sub("", s)
    for a in "أإآٱ":
        s = s.replace(a, "ا")
    s = s.replace("ى", "ي").replace("ة", "ه")
    s = s.translate(AR_DIGITS).translate(FA_DIGITS)
    # بنسيب الحروف والأرقام بس — أي ترقيم أو رمز أو مسافة بيتشال
    return "".join(ch for ch in s if ch.isalnum()).lower()


def ascii_digits(text: str) -> str:
    return text.translate(AR_DIGITS).translate(FA_DIGITS)


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def similarity(a: str, b: str) -> float:
    """١.٠ = متطابقين تمامًا بعد التوحيد. المقارنة على الحروف نفسها مش الكلمات."""
    if not a and not b:
        return 1.0
    return round(1.0 - levenshtein(a, b) / max(len(a), len(b)), 4)


def diff_window(script: str, heard: str, span: int = 18) -> str:
    """أول مكان اختلفوا فيه، بنافذة حواليه — عشان المراجعة اليدوية تبقى سريعة."""
    n = min(len(script), len(heard))
    i = 0
    while i < n and script[i] == heard[i]:
        i += 1
    a = script[max(0, i - span):i + span]
    b = heard[max(0, i - span):i + span]
    return f"{a} ⟷ {b}" if (a or b) else ""


# ---------- أكواد الموديلات وأرقام القطع ----------
def load_code_dict(path: str) -> dict:
    """قاموس النطق: code,spoken — الشكل اللي الصوت بينطق بيه الكود (عربي)."""
    out = {}
    if not path or not os.path.exists(path):
        return out
    with open(path, encoding="utf-8-sig") as f:
        for raw in f:
            raw = raw.rstrip("\n")
            if not raw.strip() or raw.lstrip().startswith("#"):
                continue
            parts = [p.strip() for p in raw.split(",")]
            if len(parts) < 2 or parts[0].lower() == "code":
                continue
            out[parts[0].upper().replace(" ", "")] = [p for p in parts[1:] if p]
    return out


def check_codes(script_line: str, heard_raw: str, code_dict: dict) -> dict:
    """كل كود في السطر لازم يظهر كامل في التفريغ. الأرقام إجباري، والحروف لاتينية أو من القاموس."""
    codes = []
    for m in CODE_RE.finditer(ascii_digits(script_line)):
        code = m.group(1).strip()
        if code not in codes:
            codes.append(code)
    if not codes:
        return {"codes": [], "missing": [], "unverified": [], "pass": True}

    heard_ascii = ascii_digits(heard_raw)
    heard_norm = normalize(heard_raw)
    # الفاصلة العشرية العربية (٫) والفاصلة (،) بتتحول لنقطة قبل سحب الأرقام
    flat = heard_ascii.replace("\u066b", ".").replace("\u060c", ".").replace(",", ".")
    tokens = re.findall(r"\d+(?:\.\d+)?", flat)
    heard_digit_tokens = set(tokens)
    heard_digits_joined = "".join(t.replace(".", "") for t in tokens)
    missing, unverified = [], []

    for code in codes:
        digits = re.sub(r"\D", "", code)
        letters = re.sub(r"[^A-Za-z]", "", code).upper()
        # قاموس النطق الأول: لو الصوت بينطق الكود بشكل معروف (مثلًا الرقم بالكلمات) يبقى عدّى
        spoken = code_dict.get(code.upper().replace(" ", ""), [])
        if any(normalize(s) and normalize(s) in heard_norm for s in spoken):
            continue
        if digits and digits not in heard_digit_tokens and digits not in heard_digits_joined:
            missing.append(code)
            continue
        if not letters:
            continue
        if re.search(r"(?<![A-Za-z])" + re.escape(letters) + r"(?![A-Za-z])", heard_ascii.upper()):
            continue
        unverified.append(code)

    return {
        "codes": codes,
        "missing": missing,
        "unverified": unverified,
        "pass": not missing and not unverified,
    }


# ---------- التفريغ ----------
class Pacer:
    def __init__(self, min_interval: float):
        self.min_interval = max(0.0, min_interval)
        self.last = 0.0

    def wait(self):
        gap = time.time() - self.last
        if gap < self.min_interval:
            time.sleep(self.min_interval - gap)
        self.last = time.time()


def _multipart(fields: dict, file_field: str, path: str, mime: str) -> tuple:
    boundary = "----gceqc" + hashlib.sha1(os.urandom(16)).hexdigest()[:16]
    body = bytearray()
    for k, v in fields.items():
        body += f"--{boundary}\r\n".encode()
        body += f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode()
        body += str(v).encode() + b"\r\n"
    fname = os.path.basename(path)
    body += f"--{boundary}\r\n".encode()
    body += f'Content-Disposition: form-data; name="{file_field}"; filename="{fname}"\r\n'.encode()
    body += f"Content-Type: {mime}\r\n\r\n".encode()
    with open(path, "rb") as f:
        body += f.read()
    body += b"\r\n" + f"--{boundary}--\r\n".encode()
    return bytes(body), "multipart/form-data; boundary=" + boundary


def _post(url: str, data: bytes, headers: dict, timeout: int = 120) -> tuple:
    # Cloudflare بيحجب user-agent بتاع urllib (error 1010)، فلازم UA واضح
    headers = dict(headers, **{"user-agent": "gce-voice-qc/1.0", "accept": "application/json"})
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers or {})


def transcribe_direct(path: str, key: str, model: str, lang: str) -> str:
    body, ctype = _multipart(
        {"model": model, "language": lang, "response_format": "json", "temperature": 0},
        "file", path, "audio/wav" if path.endswith(".wav") else "audio/mpeg",
    )
    status, raw, _ = _post(GROQ_URL, body, {"authorization": "Bearer " + key, "content-type": ctype})
    text = raw.decode("utf-8", "replace")
    try:
        j = json.loads(text or "{}")
    except json.JSONDecodeError:
        raise RuntimeError(f"groq {status}: رد مش JSON: {text[:200]}") from None
    if status != 200 or not j.get("text"):
        raise RuntimeError(f"groq {status}: {json.dumps(j, ensure_ascii=False)[:300]}")
    return j["text"]


def transcribe_router(path: str, url: str, token: str, model: str, lang: str) -> str:
    """عن طريق الـworker: خطوة stt، وبنجبر سلسلة الـwhisper تروح على Groq مش Cloudflare."""
    with open(path, "rb") as f:
        audio = base64.b64encode(f.read()).decode()
    payload = {
        "step": "stt",
        "force_fail": ["cf_whisper", "gemini_audio"],
        "input": {"audio_b64": audio,
                  "mime": "audio/wav" if path.endswith(".wav") else "audio/mpeg",
                  "model": model, "language": lang},
    }
    status, raw, _ = _post(url.rstrip("/") + "/step", json.dumps(payload).encode(),
                           {"content-type": "application/json",
                            "authorization": "Bearer " + token})
    j = json.loads(raw.decode("utf-8", "replace") or "{}")
    if status != 200 or not j.get("ok") or not j.get("text"):
        raise RuntimeError(f"router {status}: {json.dumps(j, ensure_ascii=False)[:300]}")
    return j["text"]


class Transcriber:
    def __init__(self, via: str, model: str, lang: str, interval: float, cache_dir: str, tries: int = 3):
        self.via = via
        self.model = model
        self.lang = lang
        self.pacer = Pacer(interval)
        self.cache_dir = cache_dir
        self.tries = tries
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)

    def _cache_path(self, path: str, model: str = "") -> str:
        with open(path, "rb") as f:
            h = hashlib.sha1(f.read()).hexdigest()
        key = hashlib.sha1(f"{h}|{model or self.model}|{self.lang}|{self.via}".encode()).hexdigest()[:20]
        return os.path.join(self.cache_dir, key + ".json")

    def __call__(self, path: str, model: str = "") -> tuple:
        """(النص, من الكاش؟) — model بيتغيّر للسطر الواحد (تفريغ تاني بموديل تاني)."""
        model = model or self.model
        cp = self._cache_path(path, model) if self.cache_dir else None
        if cp and os.path.exists(cp):
            with open(cp, encoding="utf-8") as f:
                return json.load(f)["text"], True

        last = None
        for attempt in range(self.tries):
            self.pacer.wait()
            try:
                if self.via == "groq":
                    text = transcribe_direct(path, os.environ["GROQ_API_KEY"], model, self.lang)
                else:
                    text = transcribe_router(path, os.environ["GCE_ROUTER_URL"],
                                             os.environ["GCE_ROUTER_TOKEN"], model, self.lang)
                if cp:
                    with open(cp, "w", encoding="utf-8") as f:
                        json.dump({"file": os.path.basename(path), "text": text,
                                   "model": model}, f, ensure_ascii=False)
                return text, False
            except Exception as e:  # noqa: BLE001
                last = e
                msg = str(e)
                # 429 = تعدّينا الحد في الدقيقة — نستنى أطول
                wait = 25 if (" 429" in msg or "rate" in msg.lower()) else 5 * (attempt + 1)
                print(f"  ! محاولة تفريغ {attempt + 1} فشلت: {msg[:160]} — استنى {wait}s",
                      file=sys.stderr, flush=True)
                time.sleep(wait)
        raise RuntimeError(f"التفريغ فشل بعد {self.tries} محاولات: {last}")


# ---------- التشغيل ----------
def clip_path(vo_dir: str, ep: str, idx: int, pattern: str) -> str:
    name = pattern.format(ep=ep, n=idx, nn=f"{idx:02d}", nnn=f"{idx:03d}")
    return os.path.join(vo_dir, name)


def regen(cmd: str, text: str, out: str) -> bool:
    if not cmd:
        return False
    env = dict(os.environ, GCE_QC_TEXT=text)
    try:
        r = subprocess.run(cmd.format(out=out), shell=True, env=env,
                           capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            print(f"  ! إعادة التوليد رجعت {r.returncode}: {(r.stderr or '').strip()[:200]}",
                  file=sys.stderr, flush=True)
        return r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 1000
    except Exception as e:  # noqa: BLE001
        print(f"  ! إعادة التوليد وقعت: {e}", file=sys.stderr, flush=True)
        return False


def words_missing(text: str, heard: str) -> list:
    """كلمات السكربت اللي مش موجودة في التفريغ خالص — تشخيص للمراجعة اليدوية، مش حكم."""
    heard_norm = normalize(heard)
    out = []
    for w in re.findall(r"\S+", text):
        n = normalize(w)
        if len(n) >= 3 and n not in heard_norm:
            out.append(w)
    return out


def judge(text: str, heard: str, threshold: float, code_dict: dict) -> dict:
    a, b = normalize(text), normalize(heard)
    sim = similarity(a, b)
    codes = check_codes(text, heard, code_dict)
    ok = sim >= threshold and codes["pass"]
    return {"similarity": sim, "codes": codes, "pass": ok,
            "words_missing": words_missing(text, heard),
            "diff": "" if ok else diff_window(a, b)}


def bless_passed(args, rows) -> int:
    """يحدّث المانيفست للسطور اللي التفريغ أكّدها — بإثبات على نفس البايتات.

    **العيب اللي بيقفله:** إعادة التوليد بتحصل **جوه** الفحص ده (`--regen-cmd`)،
    والمانيفست بيحمل بصمة الملف القديم. يعني السطر اللي اتصلّح بيفضل «مش موثّق»،
    و`wer` بيرفض يشتغل أصلًا على حلقة مش موثّقة، فالريندر بيقف على السطر اللي
    إحنا لسه مصلّحينه. الطريق الوحيد كان `--force` — وده بيبصم **كل** السطور بلا
    إثبات إنهم اتفرّغوا. التبصيم هنا بياخد إثباته من التفريغ نفسه، على نفس البايتات.
    """
    try:
        import vo_manifest as VM
    except ImportError:
        print("vo_manifest مش موجود جنب voice_qc — مفيش تبصيم (الريندر هيقف على صوت مش موثّق)")
        return 0
    mpath = os.path.join(args.ep_dir, "vo", VM.MANIFEST)
    if not os.path.exists(mpath):
        print("مفيش vo/manifest.json — مش هبصم. ابنيه: python3 tools/vo_manifest.py --build %s"
              % args.ep_dir)
        return 0
    try:
        man = json.load(open(mpath, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print("vo/manifest.json مش مقروء (%s) — مفيش تبصيم" % e)
        return 0
    known = {int(e.get("n") or 0): e for e in (man.get("lines") or [])}
    done = 0
    for r in rows:
        if r.get("verdict") not in ("pass", "pass_after_retry"):
            continue
        n = int(r["n"])
        e = known.get(n)
        if not e:
            print("%02d  مش في المانيفست — مفيش تبصيم" % n)
            continue
        p = os.path.join(args.vo_dir, r["file"])
        if not os.path.exists(p):
            continue
        cur = VM.sha256_file(p)
        if cur == (e.get("sha256") or ""):
            continue  # الملف زي ما هو — مفيش حاجة تتبصم
        proof = {"verified_by": "voice_qc/%s" % args.model,
                 "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                 "file_sha256": cur, "similarity": r.get("similarity"),
                 "note": "verdict=%s attempts=%s" % (r.get("verdict"), r.get("attempts"))}
        ok, err = VM.rebless(args.ep_dir, n, proof)
        if ok:
            done += 1
        else:
            print("%02d  مفيش تبصيم: %s" % (n, err))
    if done:
        print("ات بصم %d سطر بإثبات التفريغ" % done)
    return done


def main() -> int:
    ap = argparse.ArgumentParser(description="فحص صوت آلي بالتفريغ قبل الريندر")
    ap.add_argument("--lines", required=True, help="ملف الأسطر اللي اتولد منها الصوت")
    ap.add_argument("--vo-dir", required=True, help="مجلد ملفات الصوت")
    ap.add_argument("--ep", default="", help="رقم الحلقة (لأسماء الملفات ep41_l04.wav)")
    ap.add_argument("--pattern", default="ep{ep}_l{nn}.wav", help="شكل اسم الملف")
    ap.add_argument("--out", default="voice_qc.json", help="إيصال JSON")
    ap.add_argument("--ep-dir", default="",
                    help="مجلد الحلقة — يبصم السطور اللي اتفرّغت في vo/manifest.json "
                         "(من غير التبصيم السطر المصلَّح بيفضل موقّف الريندر)")
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    ap.add_argument("--min-interval", type=float, default=DEFAULT_INTERVAL, help="ثواني بين الطلبات")
    ap.add_argument("--retries", type=int, default=2, help="إعادات توليد للسطر الفاشل")
    ap.add_argument("--regen-cmd", default="", help='أمر إعادة التوليد، النص في $GCE_QC_TEXT و{out} مكان الملف')
    ap.add_argument("--codes", default="lexicon/voice_codes.csv", help="قاموس نطق الأكواد")
    ap.add_argument("--cache", default=".voice_qc_cache", help="كاش التفريغ (فاضي = مقفول)")
    ap.add_argument("--via", default="auto", choices=["auto", "groq", "router"])
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--tiebreak-model", default=DEFAULT_TIEBREAK,
                    help="موديل تاني بيتفرّغ بيه السطر الفاشل قبل ما يتعلّم (فاضي = مقفول). "
                         "لو عدّى، السطر بيتعلّم مراجعة يدوية «هالوسينيشن محتمل» — مش ناجح.")
    ap.add_argument("--limit", type=int, default=0, help="أول N سطر بس (للتجربة)")
    ap.add_argument("--only", default="", help="أرقام سطور مفصولة بفاصلة")
    ap.add_argument("--calibrate", action="store_true", help="يعرض توزيع التشابه ويقترح حد")
    ap.add_argument("--warn", action="store_true", help="يسجل وميوقفش (خروج 0 دايمًا)")
    args = ap.parse_args()

    via = args.via
    if via == "auto":
        via = "groq" if os.environ.get("GROQ_API_KEY") else ("router" if os.environ.get("GCE_ROUTER_URL") else "")
    if via == "groq" and not os.environ.get("GROQ_API_KEY"):
        print("GROQ_API_KEY مش موجود", file=sys.stderr); raise SystemExit(2)
    if via == "router" and not (os.environ.get("GCE_ROUTER_URL") and os.environ.get("GCE_ROUTER_TOKEN")):
        print("GCE_ROUTER_URL / GCE_ROUTER_TOKEN مش موجودين", file=sys.stderr); raise SystemExit(2)
    # مفاتيح المشروع في مكان واحد: لو البيئة فاضية، خدها من providers (الخزنة).
    # على Actions مفيش خزنة، فالسلوك زي ما هو بالظبط.
    if not via:
        try:
            _g = providers.key('groq')
            _r = providers.key('quota-router-router-token')
            if _g:
                os.environ['GROQ_API_KEY'] = _g
                via = 'groq'
            elif _r:
                os.environ.setdefault('GCE_ROUTER_TOKEN', _r)
                # اللينك من providers — مكان واحد، ومفيش اسم حساب في الريبو
                _u = providers.router_url()
                if _u:
                    os.environ.setdefault('GCE_ROUTER_URL', _u)
                via = 'router'
        except Exception:
            pass
    if not via:
        print("مفيش طريقة تفريغ: حط GROQ_API_KEY أو GCE_ROUTER_URL+GCE_ROUTER_TOKEN", file=sys.stderr); raise SystemExit(2)

    # نفس مصدر الترقيم بتاع vo_shard بالظبط — العناوين مش سطور.
    lines = lines_io.read_lines(args.lines)
    only = {int(x) for x in re.findall(r"\d+", args.only)} if args.only else None
    code_dict = load_code_dict(args.codes)
    tr = Transcriber(via, args.model, DEFAULT_LANG, args.min_interval, args.cache)

    rows, started = [], time.time()
    for idx, text in enumerate(lines, 1):
        if only and idx not in only:
            continue
        if args.limit and len(rows) >= args.limit:
            break
        path = clip_path(args.vo_dir, args.ep, idx, args.pattern)
        row = {"n": idx, "file": os.path.basename(path), "text": text}
        if not os.path.exists(path):
            row.update({"verdict": "missing", "note": "مفيش ملف صوت للسطر ده"})
            rows.append(row)
            print(f"{idx:02d}  MISSING  {row['file']}", flush=True)
            continue

        attempts, regens, verdict, heard, reason = 0, 0, "", "", ""
        tiebreak_done = False
        while True:
            heard, cached = tr(path)
            j = judge(text, heard, args.threshold, code_dict)
            attempts += 1
            if j["pass"]:
                verdict = "pass" if attempts == 1 else "pass_after_retry"
                break

            # الموديل التاني بيثبت هالوسينيشن — مش بيدّي نجاح.
            # عدّى مع التاني = مراجعة يدوية، لأن معدل القبول الغلط بتاعه مش مقيس عندنا.
            if args.tiebreak_model and not tiebreak_done:
                tiebreak_done = True
                try:
                    alt, _ = tr(path, model=args.tiebreak_model)
                    j2 = judge(text, alt, args.threshold, code_dict)
                    row["tiebreak"] = {"model": args.tiebreak_model,
                                       "similarity": j2["similarity"], "pass": j2["pass"],
                                       "heard": alt}
                    if j2["pass"]:
                        # السطر بيفضل بالتفريغ الأساسي وتشابهه — عشان الأرقام تفضل بتاعة الموديل المعتمد
                        verdict = "manual_review"
                        reason = "possible_hallucination"
                        break
                except Exception as e:  # noqa: BLE001
                    print(f"  ! تفريغ الموديل التاني فشل: {str(e)[:120]}", file=sys.stderr, flush=True)

            if regens >= args.retries or not args.regen_cmd:
                verdict = "manual_review"
                reason = reason or ("code_mismatch" if not j["codes"]["pass"] else "similarity_below_threshold")
                break
            regens += 1
            print(f"{idx:02d}  فشل ({j['similarity']:.3f}) — إعادة توليد {regens}/{args.retries}",
                  flush=True)
            if not regen(args.regen_cmd, text, path):
                verdict = "manual_review"
                reason = "regen_failed"
                break
            tiebreak_done = False
            if args.cache:  # الملف اتغيّر، فالكاش القديم مش صالح
                cp = tr._cache_path(path)
                if os.path.exists(cp):
                    os.remove(cp)

        row.update({"verdict": verdict, "reason": reason, "attempts": attempts, "heard": heard,
                    "similarity": j["similarity"], "codes": j["codes"],
                    "words_missing": j.get("words_missing", []),
                    "diff": j["diff"], "cached": cached})
        rows.append(row)
        note = ""
        if row.get("reason") == "possible_hallucination":
            note = f"هالوسينيشن محتمل — {args.tiebreak_model} فرّغه صح ({row['tiebreak']['similarity']:.3f})"
        elif j["codes"]["missing"]:
            note = "كود ناقص: " + "، ".join(j["codes"]["missing"])
        elif j["codes"]["unverified"]:
            note = "كود مش متأكد من نطقه: " + "، ".join(j["codes"]["unverified"])
        print(f"{idx:02d}  {j['similarity']:.3f}  {verdict:16s} {note or j['diff']}"[:160], flush=True)

    ran = [r for r in rows if r.get("similarity") is not None]
    summary = {
        "lines": len(rows),
        "checked": len(ran),
        "pass": sum(1 for r in ran if r["verdict"] in ("pass", "pass_after_retry")),
        "retried": sum(1 for r in ran if r["verdict"] == "pass_after_retry"),
        "manual_review": sum(1 for r in ran if r["verdict"] == "manual_review"),
        "hallucination_suspect": sum(1 for r in ran if r.get("reason") == "possible_hallucination"),
        "missing": sum(1 for r in rows if r["verdict"] == "missing"),
        "threshold": args.threshold,
        "model": args.model,
        "via": via,
        "seconds": round(time.time() - started, 1),
    }

    if args.calibrate and ran:
        sims = sorted(r["similarity"] for r in ran)
        n = len(sims)
        med = sims[n // 2] if n % 2 else round((sims[n // 2 - 1] + sims[n // 2]) / 2, 4)
        # الكليبات اللي تحت ٠.٥ مش "سليمة بتشابه ضعيف"، دي تفريغ فاشل (هالوسينيشن) —
        # بتتشال من حساب الحد عشان ما تسحبش العتبة لتحت.
        clean = [s for s in sims if s >= 0.5]
        floor = clean[0] if clean else sims[0]
        suggest = round(max(0.70, floor - 0.03), 2)
        table = {str(t): sum(1 for s in sims if s >= t) for t in (0.75, 0.80, 0.81, 0.85, 0.90)}
        summary["calibration"] = {
            "clips": n, "min": sims[0], "p10": sims[max(0, n // 10)], "median": med,
            "mean": round(sum(sims) / n, 4), "max": sims[-1],
            "lowest_clean": floor, "gross_failures": n - len(clean),
            "pass_count_by_threshold": table,
            "suggested_threshold": suggest,
            "note": "المقترح = أقل كليب سليم ناقص ٣ نقط. الكليبات اللي تحت ٠.٥ بتتحسب تفريغ فاشل مش تشابه ضعيف.",
        }
        print("\n== المعايرة ==")
        print(f"كليبات: {n} · أقل: {sims[0]:.3f} · أقل كليب سليم: {floor:.3f} · "
              f"وسيط: {med:.3f} · أعلى: {sims[-1]:.3f}")
        print("بيعدّي عند حد: " + " · ".join(f"{t} → {c}/{n}" for t, c in table.items()))
        print(f"الحد المقترح: {suggest:.2f}")

    summary["blessed"] = bless_passed(args, rows) if args.ep_dir else 0
    receipt = {"summary": summary, "lines": rows}
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(receipt, f, ensure_ascii=False, indent=2)

    print(f"\n{summary['checked']}/{summary['lines']} سطر · عدّى {summary['pass']} · "
          f"مراجعة يدوية {summary['manual_review']} · ناقص {summary['missing']} · "
          f"{summary['seconds']}s")

    if args.warn:
        return 0
    if summary["missing"]:
        return 1
    return 0 if summary["manual_review"] == 0 else 3


if __name__ == "__main__":
    sys.exit(main())
