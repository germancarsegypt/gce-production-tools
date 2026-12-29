#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""نسبة الكلمات الغلط (WER) — التفريغ مقابل السكربت المعروف.

`voice_qc` بيقيس تشابه الحروف (Levenshtein على الحروف) عشان يقرر «السطر ده
ينفع ولا لأ». ده مقياس قرار، مش مقياس فهم. السؤال «الـASR بيفهم مصري ولا لأ؟»
بيتجاوب بنسبة الكلمات الغلط: كل كلمة زيادة أو ناقصة أو مقلوبة = غلطة.

    # من كارتس + فيديو: بيقص الصوت على تايمنج كل كارت ويتفرّغ لوحده
    python3 tools/wer.py --cards /tmp/rr5/lt_pack_cards.json --audio /tmp/rr5/lt_pack_final.mp4

    # من أزواج جاهزة (ref/hyp)
    python3 tools/wer.py --pairs pairs.json

    # بوابة: يوقف لو النسبة فوق حد
    python3 tools/wer.py ... --max-wer 0.25

**مش بيبعت السكربت للموديل** — الطلب فيه الصوت بس (نفس قاعدة `voice_qc`)،
وإلا الموديل بيكتب المتوقع ويخبّي الغلط.

التوحيد زي `voice_qc` بالحرف (نفس الدالة، مش نسخة تانية): تشكيل وترقيم برّه،
(أ إ آ)→ا، ى→ي، ة→ه، أرقام عربية→لاتينية.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import voice_qc  # noqa: E402
except ImportError as _e:  # مكنة مفيهاش providers (مفيش خزنة) — الراوتر من البيئة
    if "providers" not in str(_e):
        raise
    import types as _types
    _stub = _types.ModuleType("providers")
    _stub.key = lambda name: None          # مفيش خزنة = مفيش مفتاح من هنا
    _stub.keys = lambda: {}
    sys.modules["providers"] = _stub
    import voice_qc  # noqa: E402,F811


def router_url():
    """لينك الـworker: من البيئة أو من ملف إعداد مش متتبَّع.

    اسم الحساب مكانه مش في كود أداة في ريبو عام — الكود بيقراه من بره، ولو مش
    موجود الأداة بتشتغل بغيره (مفتاح Groq في البيئة) أو بتقول السبب بكود ٢.
    """
    u = (os.environ.get("GCE_ROUTER_URL") or "").strip()
    if u:
        return u.rstrip("/")
    for p in (os.path.expanduser("~/.gce/router_url"),
              os.path.join(os.path.dirname(HERE), ".gce", "router_url")):
        if os.path.isfile(p):
            try:
                v = open(p, encoding="utf-8").read().strip()
            except OSError:
                continue
            if v:
                return v.rstrip("/")
    return ""


def asr_backend():
    """مين بيفرّغ: مفتاح Groq مباشرة، ولا الراوتر (لمكنة مفيهاش مفتاح المزوّد).

    الراوتر بياخد توكن بتاعه هو، مش مفتاح Groq — فجهاز تاني يقدر يفرّغ من غير ما
    مفتاح المزوّد يطلع من الخزنة. الترتيب: GROQ_API_KEY في البيئة → الخزنة →
    GCE_ROUTER_URL + GCE_ROUTER_TOKEN (أو توكن الراوتر من الخزنة).
    """
    forced = (os.environ.get("GCE_ASR") or "").strip().lower()
    # البيئة الأول وبعدين الخزنة: المكنة اللي معهاش خزنة لازم تشتغل بالمتغيّرات،
    # والمكنة اللي معهاش متغيّرات بتاخد من الخزنة. مش العكس.
    url = os.environ.get("GCE_ROUTER_URL")
    tok = os.environ.get("GCE_ROUTER_TOKEN")
    key = os.environ.get("GROQ_API_KEY")
    if forced == "router":
        key = None
    if not key and not (url and tok):
        try:
            import providers
            key = providers.key("groq")
            if not (url and tok):
                tok = tok or providers.key("quota-router-router-token")
                url = url or router_url()
        except Exception:
            pass
    if key:
        return {"kind": "groq", "key": key}
    if url and tok:
        return {"kind": "router", "url": url, "token": tok}
    print("مفيش طريقة تفريغ: مفيش مفتاح Groq ومفيش GCE_ROUTER_URL/TOKEN. "
          "حط GROQ_API_KEY، أو GCE_ROUTER_URL + GCE_ROUTER_TOKEN (توكن الراوتر مش مفتاح المزوّد).",
          file=sys.stderr)
    raise SystemExit(2)


def transcribe_via(backend, path, model, lang):
    if backend["kind"] == "groq":
        return voice_qc.transcribe_direct(path, backend["key"], model, lang)
    return voice_qc.transcribe_router(path, backend["url"], backend["token"], model, lang)


def transcribe(path, backend, model, lang, tries=3, min_interval=0.0):
    """تفريغ مع احترام حد المعدل. Groq على whisper-large-v3 بيدي ١٠ طلبات/دقيقة،
    و429 مش عيب في الصوت — لازم نستنى ونعيد، مش نوقف الريندر ونقول «الفحص واقع».
    الحد بيتقرا من رسالة الـ429 نفسها («try again in 6s») مش من رقم مكتوب في الكود."""
    last = None
    for attempt in range(tries):
        try:
            return transcribe_via(backend, path, model, lang)
        except Exception as e:
            last = e
            msg = str(e)
            # 429 = حد المعدل، و502/503 = الراوتر استنفد سلسلته (بيحصل مع نفس الحد).
            # الاتنين مؤقتين: نستنى ونعيد بدل ما نقول «الفحص واقع».
            transient = ('429' in msg or 'rate limit' in msg.lower()
                         or ' 502' in msg or ' 503' in msg or 'cascade_exhausted' in msg)
            if not transient:
                raise
            m = re.search(r'try again in (\d+(?:\.\d+)?)s', msg)
            wait = float(m.group(1)) + 1.5 if m else (10 * (attempt + 1))
            time.sleep(min(wait, 90))
    raise last


def transcribe_words(path, backend, model, lang, tries=3):
    """تفريغ بمواعيد الكلمات في نداء واحد — بدل نداء لكل سطر.

    حد المعدل على Groq هو ١٠ طلبات/دقيقة **لكل المؤسسة**، وقيسته: turbo وlarge-v3
    الاتنين بيقفوا عند نفس السقف. يعني ٦٠ سطر = ٦٠ طلب = ~٦٫٥ دقيقة مهما عملت.
    نداء واحد على الحلقة كلها + مواعيد الكلمات بيرجّع نفس التقسيم في ثواني.
    """
    if backend["kind"] == "router":
        return transcribe_words_router(path, backend, model, lang, tries)
    key = backend["key"]
    body, ctype = voice_qc._multipart(
        {"model": model, "language": lang, "response_format": "verbose_json",
         "timestamp_granularities[]": "word", "temperature": 0},
        "file", path, "audio/wav" if path.endswith(".wav") else "audio/mpeg")
    last = None
    for attempt in range(tries):
        try:
            status, raw, _ = voice_qc._post(voice_qc.GROQ_URL, body,
                                            {"authorization": "Bearer " + key,
                                             "content-type": ctype})
            text = raw.decode("utf-8", "replace")
            j = json.loads(text or "{}")
            if status == 200 and j.get("words"):
                return j["words"]
            if status == 429:
                m = re.search(r'try again in (\d+(?:\.\d+)?)s', text)
                time.sleep(min((float(m.group(1)) + 1.5) if m else 10 * (attempt + 1), 90))
                last = RuntimeError(text[:200])
                continue
            raise RuntimeError("groq %s: %s" % (status, text[:200]))
        except json.JSONDecodeError:
            last = RuntimeError("رد مش JSON")
    raise last or RuntimeError("فشل التفريغ")


def transcribe_words_router(path, backend, model, lang, tries=3):
    """مواعيد الكلمات عن طريق الراوتر — التوكن بتاع الراوتر مش مفتاح Groq."""
    import base64 as _b64
    audio = _b64.b64encode(open(path, "rb").read()).decode()
    payload = {"step": "stt", "force_fail": ["cf_whisper", "gemini_audio"],
               "input": {"audio_b64": audio, "mime": "audio/wav",
                         "model": model, "language": lang, "words": True}}
    last = None
    for attempt in range(tries):
        status, raw, _ = voice_qc._post(backend["url"].rstrip("/") + "/step",
                                        json.dumps(payload).encode(),
                                        {"content-type": "application/json",
                                         "authorization": "Bearer " + backend["token"]})
        text = raw.decode("utf-8", "replace")
        try:
            j = json.loads(text or "{}")
        except json.JSONDecodeError:
            raise RuntimeError("الراوتر رد مش JSON: " + text[:200])
        w = ((j.get("extra") or {}).get("words") or j.get("words") or [])
        if status == 200 and j.get("ok") and w:
            return w
        last = RuntimeError("الراوتر %s: %s" % (status, text[:200]))
        if status in (429, 502, 503) or 'cascade_exhausted' in text:
            m = re.search(r'try again in (\d+(?:\.\d+)?)s', text)
            time.sleep(min((float(m.group(1)) + 1.5) if m else 10 * (attempt + 1), 90))
            continue
        break
    raise last


def _dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float((r.stdout or "").strip())
    except ValueError:
        return None


def concat_vo(ep, man, workdir):
    """يلزق ملفات الصوت بترتيب السطور — والطول لازم يطابق المانيفست.

    **العيب اللي الملف ده بيقفله:** ملفات الصوت مش كلها بنفس معدل العينة
    (ep40 فيها 44100 و24000). دمج معدلات مختلفة بالـconcat demuxer طلّع ملف
    **١٣١٫٣٠ ث** بدل **١٣٦٫١٢ ث** — ٤٫٨٢ ث ناقصة. وكل توقيت سطر بيتحسب من
    مدد المانيفست، فالنقص ده بيزح السطور تدريجيًا: السطور الأخيرة بتتقاس على
    صوت مش بتاعها، والنتيجة رقم WER كداب (ep40 طلع ٩٤٫١٪ وهو مش كده).

    الحل: كل ملف بيتوحّد لـ24k مونو الأول، وبعد اللزق الطول بيتقاس ويتقارن
    بمجموع المانيفست — فرق أكبر من ٠٫٥٪ = وقفة، مش قياس.
    """
    parts = []
    for e in man["lines"]:
        src = os.path.join(os.path.abspath(ep), "vo", e["file"])
        dst = os.path.join(workdir, "n_%03d.wav" % int(e["n"]))
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-ac", "1",
                            "-ar", "24000", "-c:a", "pcm_s16le", dst],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(dst):
            raise RuntimeError("مش قادر أجهّز %s: %s" % (e["file"], (r.stderr or "")[-200:]))
        parts.append(dst)
    lst = os.path.join(workdir, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for pth in parts:
            f.write("file '%s'\n" % pth)
    out = os.path.join(workdir, "ep_concat.wav")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                        "-i", lst, "-ac", "1", "-ar", "24000", out],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(out):
        raise RuntimeError("مش قادر ألزق الصوت: " + (r.stderr or "")[-200:])
    want = sum(float(e["dur"]) for e in man["lines"])
    got = _dur(out)
    if got is None:
        raise RuntimeError("مش قادر أقرا طول الملف الملزوق")
    if abs(got - want) > max(0.5, 0.005 * want):
        raise RuntimeError("الملف الملزوق %.2f ث والمانيفست بيقول %.2f ث — "
                           "فرق %.2f ث بيزح السطور، ومفيش قياس على صوت مزحوز"
                           % (got, want, abs(got - want)))
    return out


def _stale_lines(ep):
    """السطور اللي نصها اتغيّر بعد ما اتسجلت — (set, مشاكل تانية).

    المانيفست بيحمل `text_sha256` للنص اللي الصوت اتولد منه. لو الكارت اتغيّر بعد
    كده، السطر ده **صوته مش بتاع نصه الحالي**، وأي WER عليه بيقارن حاجة بحاجة
    تانية. الحل: يتشال من الرقم ومن «اتسمع تاني»، ويتقال لوحده.

    ولو فيه مشكلة تانية (بصمة ملف صوت مختلفة، مانيفست ناقص) — دي مش قديمة، دي
    صوت مش موثّق، ولازم توقف.
    """
    import vo_manifest as VM
    ok, problems, man = VM.verify(ep)
    if ok:
        return set(), [], man
    stale = set()
    hard = []
    script_changed = False
    for p in problems:
        # «بصمة السكربت مختلفة» مش مشكلة لوحدها — التغيير بيظهر سطر سطر تحت.
        # لو مظهرش ولا سطر، يبقى المانيفست نفسه مش متسق.
        if 'نص الحلقة اتغيّر' in p or 'بصمة السكربت مختلفة' in p:
            script_changed = True
            continue
        if 'نص السطر في المانيفست مختلف' in p:
            m = re.search(r'سطر (\d+)', p)
            if m:
                stale.add(int(m.group(1)))
                continue
        hard.append(p)
    if script_changed and not stale:
        hard.append('بصمة السكربت مختلفة ومفيش سطر اتحدد — المانيفست مش متسق')
    return stale, hard, man


def from_ep_single(ep, model, lang):
    """حلقة كاملة في نداء تفريغ واحد — نفس بوابة السطر، بلا حد المعدل."""
    import vo_manifest as VM
    stale, hard, man = _stale_lines(ep)
    if hard:
        print("الصوت مش موثّق — " + " · ".join(hard)[:300], file=sys.stderr); raise SystemExit(2)
    if stale:
        print("تنبيه: %d سطر نصهم اتغيّر بعد التسجيل — مش داخلين في الرقم: %s"
              % (len(stale), "،".join(map(str, sorted(stale)))), file=sys.stderr)
    lines, err = VM.spoken_lines(ep)
    if err:
        print(err, file=sys.stderr); raise SystemExit(2)
    backend = asr_backend()
    work = tempfile.mkdtemp(prefix="wersc_")
    # التقسيم هنا بالمدد: كلمة على الحد بين سطرين ممكن تقع في السطر الغلط.
    # اتقاس على s107: أتشيرد (أسرع ٢٣٪) طلع ٢١٫٣٪ كده و٢٣٫٩٪ بـ--per-line على نفس
    # السطور — والفرق كله كان كلمات زيادة في آخر السطر («ولو» · «ولما» · «وفي»).
    # الرقم السريع ده للمرور السريع؛ أي **مقارنة** بين صوتين تتعمل بـ--per-line.
    print("تنبيه: تقسيم بالمدد (سريع) — كلمة على الحد ممكن تتسرّب للسطر اللي قبله. "
          "للمقارنة بين صوتين استخدم --per-line", flush=True)
    words_ts = transcribe_words(concat_vo(ep, man, work), backend, model, lang)
    # حدود كل سطر من مدد المانيفست (نفس الترتيب اللي اتلزق بيه)
    bounds, acc = [], 0.0
    for e in man["lines"]:
        d = float(e["dur"])
        bounds.append((e["n"], acc, acc + d))
        acc += d
    buckets = {n: [] for n, _, _ in bounds}
    for w in words_ts:
        mid = (float(w.get("start", 0)) + float(w.get("end", 0))) / 2.0
        for n, a, b in bounds:
            if a <= mid < b:
                buckets[n].append(w.get("word") or "")
                break
        else:
            buckets[bounds[-1][0]].append(w.get("word") or "") if mid >= bounds[-1][2] else None
    rows = []
    for n, _, _ in bounds:
        row = one_pair(lines[n - 1], " ".join(buckets[n]))
        row["card"] = n
        row["dur"] = float(next(e["dur"] for e in man["lines"] if int(e["n"]) == n))
        if n in stale:
            row["stale"] = True
        rows.append(row)
    return rows


def words(text):
    """كلمات موحّدة. `voice_qc.normalize` بتشيل المسافات (قرارها هي)، فبنوّحد
    كل كلمة لوحدها ونجمّعها بمسافة — نفس التوحيد، بس محافظ على حدود الكلمات."""
    out = []
    for tok in (text or '').split():
        t = voice_qc.normalize(tok)
        if t:
            out.append(t)
    return out


def edit_ops(ref, hyp):
    """Levenshtein على الكلمات، وبيرجّع الغلطات بالاسم."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1,
                          d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    ops = []
    i, j = n, m
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            if ref[i - 1] != hyp[j - 1]:
                ops.append(('بدّل', ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            ops.append(('ناقص', ref[i - 1], ''))
            i -= 1
        else:
            ops.append(('زايد', '', hyp[j - 1]))
            j -= 1
    return d[n][m], list(reversed(ops))


# ------------------------------------------------------------ أسماء لاتينية
# الـASR بيكتب أسماء المصطلحات لاتيني (Kawich · Benzine · Marwaha) وهي **مش
# غلطة** — دي طريقة الكتابة. الرقم الخام بيحسبها غلط، والرقم اللي بيحكم لازم
# يستثنيها. مش بنخمّن الشكل اللاتيني: أي كلمة لاتيني في التفريغ بتتحول لعلامة
# اسم، وأي كلمة من المعجم في السكريبت بتتحول لنفس العلامة — فالاسم اللي اتقال
# صح واتكتب لاتيني بيتحسب صح، والاسم اللي اتكتب عربي غلط بيفضل غلطة.
NAME_MARK = '\u00a7اسم'
_NAMES = None          # بيتظبّط من main — عشان كل المسارات تحسب نفس الحاجة
LATIN = re.compile(r'[A-Za-z]')


def load_names(path=''):
    """أسماء المصطلحات من المعجم — بالتعريف ومع «ال» وبدونها."""
    import csv
    cands = [path,
             os.path.join(os.path.dirname(HERE), 'lexicon', 'terms_master.csv'),
             '/downloads/terms_master.csv']
    p = next((c for c in cands if c and os.path.isfile(c)), None)
    if not p:
        return set(), ''
    names = set()
    with open(p, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            term = (row.get('المصطلح') or '').strip()
            for part in re.split(r'[/،,]', term):
                part = part.strip()
                if not part:
                    continue
                forms = [part]
                if part.startswith('ال') and len(part) > 3:
                    forms.append(part[2:])
                else:
                    forms.append('ال' + part)
                for v in forms:
                    w = voice_qc.normalize(v)
                    if w:
                        names.add(w)
    return names, p


def neutralize(toks, names):
    """كلمة معجم أو كلمة لاتيني → علامة اسم واحدة. الأسماء المتتالية تتلزق.

    بيرجّع (التوكنات، عدد الأسماء اللي اتكتبت لاتيني).
    """
    out, latin, prev, prev_latin = [], 0, False, False
    for t in toks:
        is_latin = bool(LATIN.search(t))
        if (names and t in names) or is_latin:
            if not prev:
                out.append(NAME_MARK)
            if is_latin and not prev_latin:
                latin += 1
            prev, prev_latin = True, is_latin
        else:
            out.append(t)
            prev = prev_latin = False
    return out, latin


NUM_NORM = True   # تطبيع الأرقام على الطرفين — بيتقفل بـ--no-num-norm


def num_collapse(tokens):
    """كلمات الأرقام → قيمتها: («مية», «وتلاتة», «وسبعين») → «173».

    **ليه:** السكربت مكتوب بالكلام («ستاشر مللي») والتفريغ الآلي بيكتب أرقام
    («16 ملي»). المقارنة الحرفية بتعدّ ده غلطة نطق، وهو تطبيع — في ep40 كان
    ٢٤ من ١١٩ غلطة (٢٠٪) من النوع ده بالظبط.
    """
    import arabic_numbers as AN
    out, i, n = [], 0, len(tokens)
    while i < n:
        hit = None
        for span in range(min(6, n - i), 0, -1):
            chunk = ' '.join(tokens[i:i + span])
            try:
                p = AN.parse(chunk)
            except Exception:  # noqa: BLE001
                p = []
            # لازم الرقم يستهلك **كل** المقطع: `parse` بتتخطى الكلمات اللي مش أرقام،
            # فمن غير الشرط ده جملة كاملة بتتحول لرقم واحد (حصل: ٦ كلمات → «2000»).
            if (len(p) == 1 and p[0].get('kind') == 'words' and p[0].get('value') is not None
                    and (p[0].get('text') or '').strip() == chunk.strip()):
                hit = (span, str(int(p[0]['value']))
                       if float(p[0]['value']).is_integer() else str(p[0]['value']))
                break
        if hit:
            out.append(hit[1])
            i += hit[0]
            continue
        t = tokens[i].translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789'))
        # «و5206» = «و» + رقم. من غير الشيل ده السطر اللي التفريغ سمع رقمه صح
        # بيتحسب غلط (حصل في ep40 سطر ١٠: «و5206 ملي» مقابل «وخمسة آلاف وميتين وستة»).
        m = re.fullmatch(r'[و]?(\d+(?:\.\d+)?)', t)
        if m:
            t = m.group(1)
        out.append(t)
        i += 1
    return out


def one_pair(ref_text, hyp_text, names=None):
    """سطر واحد: الرقم الخام، والرقم بعد ما الأسماء اللاتينية تتحسب صح."""
    if names is None:
        names = _NAMES
    r, h = words(ref_text), words(hyp_text)
    if NUM_NORM:
        r, h = num_collapse(r), num_collapse(h)
    err, ops = edit_ops(r, h)
    row = {'ref_words': len(r), 'errors': err,
           'wer': (err / len(r)) if r else None, 'ops': ops,
           'ref': ref_text, 'hyp': hyp_text}
    if names is not None:
        rn, _ = neutralize(r, names)
        hn, latin = neutralize(h, names)
        err_n, ops_n = edit_ops(rn, hn)
        row['errors_named'] = err_n
        row['wer_named'] = (err_n / len(r)) if r else None
        row['latin_names'] = latin
        row['ops_named'] = ops_n
    return row


LINE_REDO = 0.35   # فوق كده السطر «اتسمع تاني» — مش نص يتعدّل
SHORT_LINE = 2.0   # تحت كده كلمة واحدة = السطر كله: يتشاف بالعين قبل التسجيل


def brief(rows, ep, model, threshold=LINE_REDO):
    """التقرير اللي بيتقرا فعلًا: الحلقة + أسوأ ٣ سطور، أو «نضيفة».

    الـWER مش مسابقة بين أصوات — هو بيمسك **سطر مش مفهوم**. عشان كده المخرج
    الافتراضي مالوش أرقام لكل سطر: رقم الحلقة، وأسوأ ٣ بأرقامهم، وخلاص.
    فوق العتبة = **إعادة تسجيل**، مش تعديل نص: التفريغ بيمسك النطق، وتغيير النص
    عشان الرقم ينزل هو الغلط اللي إحنا بنحاربه.

    بيرجّع (نص التقرير, كود الخروج): ٠ نضيفة · ٣ فيه سطر محتاج إعادة.
    """
    # سطر فشل فيه نظامين مستقلين **بطرق مختلفة** = ضعف قياس، مش سطر وحش.
    # نظامين سمعوا حاجتين مختلفين معناها إن الصوت مش واضح للآلة، ومش دليل إن
    # السطر غلط. ده مايتحطش في «اتسمع تاني» — بيتحط في خانة تانية.
    stale = [r for r in rows if r.get('stale')]
    live = [r for r in rows if not r.get('stale')]
    ranked = sorted((r for r in live if r.get('wer') is not None),
                    key=lambda r: r['wer'], reverse=True)
    head0 = '%s · %d سطر · %s' % (ep or '—', len(rows), model)
    if rows and len(stale) == len(rows):
        # كل السطور نصها اتغيّر بعد التسجيل: الحلقة **مش مقاسة**، ومش «نضيفة».
        return (head0 + '\nمش مقاسة: كل السطور نصها اتغيّر بعد ما اتسجلت — '
                'التفريغ بيتكلم عن نص تاني. أعد التسجيل أو أعد بناء المرجع.'), 2

    def weak(r):
        sec = r.get('second_hyp')
        return bool(sec) and r['wer'] >= threshold and (sec.strip() != (r.get('hyp') or '').strip())

    weak_rows = [r for r in ranked if weak(r)]
    bad = [r for r in ranked if r['wer'] >= threshold and not weak(r)]
    head = '%s · %d سطر%s · WER %s · %s' % (
        ep or '—', len(rows),
        (' (%d تفريغ قديم مستثنى)' % len(stale)) if stale else '',
        '—' if not live or live[0].get('wer') is None else '%.1f%%' % (
            sum(r['errors'] for r in live) / max(1, sum(r['ref_words'] for r in live)) * 100),
        model)
    def tag(r):
        bits = []
        if r.get('dur') is not None:
            bits.append('%.1f ث' % float(r['dur']))
        bits.append('%d كلمة' % len((r.get('ref') or '').split()))
        if float(r.get('dur') or 99) < SHORT_LINE and len((r.get('ref') or '').split()) <= 6:
            bits.append('قصير — كلمة واحدة = السطر كله')
        return ' · '.join(bits)

    lines = []
    if bad:
        worst = ' · '.join('سطر %s (%.0f%% · %s)' % (r.get('card', '?'), r['wer'] * 100, tag(r))
                           for r in bad[:3])
        lines.append('اتسمع تاني: %d سطر · أسوأ ٣: %s' % (len(bad), worst))
    if weak_rows:
        lines.append('ضعف قياس (مش إعادة تسجيل): %s'
                     % ' · '.join('سطر %s' % r.get('card', '?') for r in weak_rows[:5]))
    if stale:
        lines.append('تفريغ قديم (متحسبش): %s'
                     % ' · '.join('سطر %s' % r.get('card', '?') for r in stale[:5]))
    if not lines:
        return head + ' · نضيفة', 0
    return head + '\n' + '\n'.join(lines), 3


def floor_check(path, model, lang, max_age_days):
    """الأرضية: هل رقم المرجع موجود، وبيخص نفس الصوت ونفس الموديل، ولسه جديد؟

    بوابة بتعدّي لما الأرضية مش موجودة مش بوابة — أي رقم بيتقاس في الفراغ
    بيبان زي أي رقم. كل سبب رفض ليه جملته، عشان اللي بيقرا يعرف يعمل إيه.
    """
    if not path:
        return False, 'مفيش أرضية محدّدة (--floor)', None
    if not os.path.isfile(path):
        return False, 'ملف الأرضية مش موجود: %s' % path, None
    try:
        with open(path, encoding='utf-8') as f:
            rec = json.load(f)
    except Exception as e:  # noqa: BLE001
        return False, 'الأرضية مش مقروءة: %s' % str(e)[:120], None
    if not isinstance(rec, dict) or rec.get('tool') != 'wer_calib':
        return False, 'الملف ده مش أرضية معايرة (مكتوب في %s مش wer_calib)' % path, rec
    if not (rec.get('script') or {}).get('sha256'):
        return False, 'الأرضية مش مربوطة بالسكريبت اللي اتقاست عليه', rec
    if rec.get('model') != model:
        return False, 'الأرضية على موديل %s والفحص على %s' % (rec.get('model'), model), rec
    if rec.get('lang') != lang:
        return False, 'الأرضية على لغة %s والفحص على %s' % (rec.get('lang'), lang), rec
    if not (rec.get('tts') or {}).get('voice'):
        return False, 'الأرضية مش موثّقة الصوت (بأي صوت اتقاست؟)', rec
    if rec.get('wer_named') is None:
        return False, 'الأرضية من غير رقم', rec
    import datetime as _dt
    try:
        when = _dt.datetime.fromisoformat(str(rec.get('measured_at')))
    except Exception:  # noqa: BLE001
        return False, 'الأرضية من غير تاريخ قياس', rec
    now = _dt.datetime.now(when.tzinfo) if when.tzinfo else _dt.datetime.now()
    age = (now - when).total_seconds() / 86400.0
    if age > max_age_days:
        return False, 'الأرضية قديمة (%.0f يوم) — الصوت أو الموديل ممكن يكونوا اتغيّروا' % age, rec
    return True, '', rec


def cards_of(data):
    """قايمة الكروت من أي شكل اتنين: قايمة، أو dict فيه `cards`.

    `render30` بيكتب قايمة، وخط الإنتاج بيبعت dict فيه بيانات الحلقة + `cards`.
    الاتنين نفس المحتوى، والاختلاف في الشكل كان بيوقّع القراءة.
    """
    if isinstance(data, dict):
        data = data.get('cards')
    return list(data or [])


def ref_text_of(card):
    """النص **المنطوق** للكارت — `cap` الأول.

    `sub` هو نص الشاشة، وممكن يكون مختصر عن اللي اتقال (في ep40 سطرين كده:
    «أوسع وأعلى من اللي قبلها» على الشاشة مقابل الجملة الكاملة منطوقة). القياس
    على المختصر بيحسب الكلمات اللي اتقالت ومالهاش مكان في المرجع كأنها زيادة
    في السمع — رقم كداب.
    """
    for k in ('cap', 'sub', 'title'):
        t = (card.get(k) or '').strip()
        if t:
            return t
    return ''


def from_cards(cards_path, audio_path, model, lang, workdir, only_line=None, interval=0.0):
    cards = cards_of(json.load(open(cards_path, encoding='utf-8')))
    if not cards:
        print('مفيش كروت في %s' % cards_path, file=sys.stderr)
        raise SystemExit(2)
    field = next((k for k in ('cap', 'sub', 'title') if (cards[0].get(k) or '').strip()), '—')
    print('المرجع: %s · %d كارت' % (field, len(cards)), flush=True)
    if only_line:
        cards = [c for c in cards if int(c.get('card') or c.get('line') or 0) == only_line]
    wav = os.path.join(workdir, 'full.wav')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', audio_path, '-vn',
                    '-ac', '1', '-ar', '24000', wav], check=True)
    backend = asr_backend()
    rows = []
    for c in cards:
        seg = os.path.join(workdir, 'c%s.wav' % c.get('card', len(rows) + 1))
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', wav, '-ss', str(c['start']),
                        '-to', str(c['end']), seg], check=True)
        heard = transcribe(seg, backend, model, lang, min_interval=interval)
        ref = ref_text_of(c)
        row = one_pair(ref, heard)
        row['card'] = c.get('card')
        rows.append(row)
    return rows


def from_vo(vo_path, ref_text, model, lang):
    """سطر واحد: ملف صوت + نصه المعروف. ده اللي البوابة بتستخدمه سطر-بسطر."""
    backend = asr_backend()
    heard = transcribe(vo_path, backend, model, lang)
    row = one_pair(ref_text, heard)
    row['card'] = os.path.basename(vo_path)
    return [row]


def from_ep(ep, model, lang, interval=0.0):
    """حلقة كاملة: كل سطر صوت بيتفرّغ ويتقارن بسطره من cards.csv.

    الأرقام هنا على مستوى الحلقة (مئات الكلمات) — وده الرقم اللي ينفع قرار.
    الغلط السطر-بسطر بيتشاف بـ--vo/--line، لأن سطر واحد من ٦٠ بيغرق في المتوسط.
    """
    import vo_manifest as VM
    stale, hard, man = _stale_lines(ep)
    if hard:
        print('الصوت مش موثّق — ' + ' · '.join(hard)[:300], file=sys.stderr); raise SystemExit(2)
    if stale:
        print('تنبيه: %d سطر نصهم اتغيّر بعد التسجيل — مش داخلين في الرقم: %s'
              % (len(stale), '،'.join(map(str, sorted(stale)))), file=sys.stderr)
    lines, err = VM.spoken_lines(ep)
    if err:
        print(err, file=sys.stderr); raise SystemExit(2)
    backend = asr_backend()
    rows = []
    for e in man['lines']:
        n = int(e['n'])
        heard = transcribe(os.path.join(ep, 'vo', e['file']), backend, model, lang, min_interval=interval)
        row = one_pair(lines[n - 1], heard)
        row['card'] = n
        rows.append(row)
    return rows


def report(rows, max_wer=None, as_json=False, max_line_wer=None,
           floor=None, wiggle=0.05):
    tot_w = sum(r['ref_words'] for r in rows)
    tot_e = sum(r['errors'] for r in rows)
    wer = (tot_e / tot_w) if tot_w else None
    named = any('errors_named' in r for r in rows)
    tot_en = sum(r.get('errors_named', r['errors']) for r in rows) if named else None
    wer_n = (tot_en / tot_w) if (named and tot_w) else None
    latin = sum(r.get('latin_names', 0) for r in rows) if named else 0
    if as_json:
        print(json.dumps({'rows': rows, 'ref_words': tot_w, 'errors': tot_e,
                          'wer': wer, 'errors_named': tot_en, 'wer_named': wer_n,
                          'latin_names': latin}, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            w = '—' if r['wer'] is None else '%d%%' % round(r['wer'] * 100)
            print('  كارت %-3s %-4s %d/%d  %s' % (r.get('card', '?'), w, r['errors'],
                                                  r['ref_words'], r['ref'][:44]))
            for kind, a, b in r['ops']:
                print('      %-5s %s → %s' % (kind, a or '∅', b or '∅'))
        print('الكلمات الغلط: %d من %d · WER = %s' % (tot_e, tot_w,
                                                    '—' if wer is None else '%.1f%%' % (wer * 100)))
        if named:
            print('بعد حساب الأسماء اللاتينية: %d من %d · WER = %.1f%%  (%d اسم اتكتب لاتيني)'
                  % (tot_en, tot_w, wer_n * 100, latin))
        if max_line_wer is not None:
            worst = max((r for r in rows if r['wer'] is not None), key=lambda r: r['wer'], default=None)
            if worst and worst['wer'] >= max_line_wer:
                print('  أسوأ سطر: كارت %s بـ%.0f%% — ده مش غلط إملاء، ده صوت مش بتاع السطر'
                      % (worst.get('card', '?'), worst['wer'] * 100))
    if max_line_wer is not None:
        for r in rows:
            if r['wer'] is not None and r['wer'] >= max_line_wer:
                return 3
    if max_wer is not None and wer is not None and wer > max_wer:
        return 3
    if floor is not None:
        if wer_n is None:
            print('الأرضية موجودة والرقم مش متقاس — البوابة مش بتعدّي على رقم ناقص')
            return 3
        ceiling = float(floor['wer_named']) + wiggle
        print('الأرضية: %.1f%% · الحد المسموح %.1f%% · إحنا %.1f%%'
              % (float(floor['wer_named']) * 100, ceiling * 100, wer_n * 100))
        if wer_n > ceiling:
            print('الفرق عن الأرضية: +%.1f نقطة — التفريغ أبعد من أرضية الأداة'
                  % ((wer_n - float(floor['wer_named'])) * 100))
            return 3
        print('الفرق عن الأرضية: %+.1f نقطة — في حدود الأداة'
              % ((wer_n - float(floor['wer_named'])) * 100))
    return 0


def main():
    ap = argparse.ArgumentParser(description='نسبة الكلمات الغلط بين السكربت والتفريغ')
    ap.add_argument('--cards', default='', help='cards.json فيه start/end/title/sub')
    ap.add_argument('--audio', default='', help='الفيديو أو الـwav اللي فيه الصوت')
    ap.add_argument('--pairs', default='', help='JSON: [{"ref":..,"hyp":..}, ...]')
    ap.add_argument('--line', type=int, default=0, help='رقم الكارت/السطر بس (٠ = الكل)')
    ap.add_argument('--ep', default='', help='مجلد حلقة كاملة (مع vo/manifest.json)')
    ap.add_argument('--per-line', action='store_true',
                    help='طلب تفريغ لكل سطر (بطيء: حد Groq ١٠/دقيقة). الافتراضي نداء واحد')
    ap.add_argument('--vo', default='', help='ملف صوت سطر واحد (مع --text)')
    ap.add_argument('--text', default='', help='نص السطر المعروف (مع --vo)')
    ap.add_argument('--model', default=voice_qc.DEFAULT_MODEL)
    ap.add_argument('--lang', default='ar')
    ap.add_argument('--interval', type=float, default=6.5,
                    help='ثواني بين الطلبات (Groq: ١٠ طلبات/دقيقة على whisper-large-v3)')
    ap.add_argument('--max-wer', type=float, default=None,
                    help='بوابة على متوسط الحلقة: خروج 3 لو فوق الحد')
    ap.add_argument('--max-line-wer', type=float, default=None,
                    help='بوابة على أسوأ سطر: خروج 3 لو سطر واحد عدّى الحد (صوت متبدّل)')
    ap.add_argument('--floor', default='',
                    help='إيصال أرضية من wer_calib.py — الرقم بيتحكم بيه مش لوحده')
    ap.add_argument('--floor-wiggle', type=float, default=0.05,
                    help='كام نقطة فوق الأرضية تتحسب طبيعية (افتراضي 0.05)')
    ap.add_argument('--floor-max-age', type=float, default=30.0,
                    help='أقصى عمر للأرضية بالأيام قبل ما تتحسب قديمة (افتراضي 30)')
    ap.add_argument('--brief', action='store_true',
                    help='تقرير مختصر: الحلقة + أسوأ ٣ سطور، أو «نضيفة» (خروج ٣ لو فيه سطر محتاج إعادة)')
    ap.add_argument('--second-model', default='',
                    help='موديل تاني للسطور المتخطية العتبة بس — نظامين غلطوا بطرق '
                         'مختلفة = ضعف قياس مش سطر وحش (بيكلّف طلب لكل سطر متخطي)')
    ap.add_argument('--redo-above', type=float, default=LINE_REDO,
                    help='عتبة «اتسمع تاني» للسطر (افتراضي %.2f)' % LINE_REDO)
    ap.add_argument('--no-num-norm', action='store_true',
                    help='اقفل تطبيع الأرقام (السكربت بالحروف والتفريغ بالأرقام)')
    ap.add_argument('--no-names', action='store_true',
                    help='اقفل حساب الأسماء اللاتينية (الرقم الخام بس)')
    ap.add_argument('--names-file', default='', help='ملف المصطلحات (افتراضي lexicon/terms_master.csv)')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--out', default='', help='ملف إيصال JSON بالنتيجة (يتكتب في سجل الرندر)')
    a = ap.parse_args()
    # سطر واحد = البوابة اللي بتكشف صوت متبدّل. الافتراضي إنها ترفض، مش تقيس وخلاص.
    if a.vo and a.text and a.max_line_wer is None:
        a.max_line_wer = 0.8
    global _NAMES
    names, names_src = (None, '') if a.no_names else load_names(a.names_file)
    global NUM_NORM
    if a.no_num_norm:
        NUM_NORM = False
    _NAMES = names
    floor = None
    if a.floor:
        ok, why, floor = floor_check(a.floor, a.model, a.lang, a.floor_max_age)
        if not ok:
            print('الأرضية مش صالحة — ' + why)
            print('البوابة مابتعدّيش على رقم من غير مرجع. شغّل: python3 tools/wer_calib.py')
            return 3
        print('الأرضية: %s (%s · %s)' % (a.floor, floor['tts']['voice'],
                                        floor.get('measured_at', '')[:10]))
    if a.pairs:
        rows = [one_pair(p['ref'], p['hyp'], names) for p in json.load(open(a.pairs, encoding='utf-8'))]
    elif a.ep:
        try:
            rows = (from_ep(a.ep, a.model, a.lang, a.interval) if a.per_line
                    else from_ep_single(a.ep, a.model, a.lang))
        except RuntimeError as e:
            # حد المعدل/الحد اليومي مش عيب في الأداة — رفض واضح برسالة، مش traceback.
            msg = str(e)
            if 'per day' in msg or 'Rate limit' in msg:
                print('GATE: حد Groq اليومي خلص (١٠٠ طلب/يوم لكل مؤسسة) — '
                      'مفيش قياس النهاردة. الرسالة: %s' % msg[:200], file=sys.stderr)
            else:
                print('GATE: التفريغ فشل — %s' % msg[:300], file=sys.stderr)
            return 2
    elif a.vo and a.text:
        rows = from_vo(a.vo, a.text, a.model, a.lang)
    elif a.cards and a.audio:
        work = tempfile.mkdtemp(prefix='wer_')
        rows = from_cards(a.cards, a.audio, a.model, a.lang, work, a.line or None, a.interval)
        if not rows:
            print('مفيش كارت بالرقم %s' % a.line, file=sys.stderr); raise SystemExit(2)
    else:
        ap.error('محتاج --cards و--audio، أو --vo و--text، أو --pairs')
    if a.second_model and a.ep and rows:
        # الرأي التاني بيتطلب للسطور المتخطية العتبة بس — مش للحلقة كلها.
        try:
            import vo_manifest as VM
            ok2, _pr2, man2 = VM.verify(a.ep)
            if ok2:
                vo_dir = VM.resolve_vo(a.ep)
                files = {int(e["n"]): e["file"] for e in man2["lines"]}
                for r in rows:
                    if r.get("wer") is None or r["wer"] < a.redo_above:
                        continue
                    card = int(r.get("card") or 0)
                    if card not in files:
                        continue
                    try:
                        r["second_hyp"] = transcribe(os.path.join(vo_dir, files[card]),
                                                     asr_backend(), a.second_model, a.lang,
                                                     min_interval=a.interval)
                        r["second_model"] = a.second_model
                    except Exception as e:  # noqa: BLE001
                        r["second_error"] = str(e)[:120]
        except Exception as e:  # noqa: BLE001
            print("الرأي التاني اتفشل: %s" % str(e)[:160], file=sys.stderr)

    if a.brief:
        txt, rc_b = brief(rows, os.path.basename((a.ep or '').rstrip('/')) or a.ep,
                          a.model, a.redo_above)
        print(txt, flush=True)
        if a.out:
            bad = _write_receipt(rows, a, rc_b)
            if bad:
                return bad
        return rc_b
    rc = report(rows, a.max_wer, a.json, a.max_line_wer, floor, a.floor_wiggle)
    if a.out:
        bad = _write_receipt(rows, a, rc)
        if bad:
            return bad
    return rc


def _write_receipt(rows, a, rc):
    """الإيصال في مكان واحد — الوضع المختصر والكامل بيكتبوا نفس الشكل."""
    if a.out:
        tw = sum(r['ref_words'] for r in rows)
        te = sum(r['errors'] for r in rows)
        ten = sum(r.get('errors_named', r['errors']) for r in rows)
        # بصمة السكربت اللي اتقاس عليه — من غيرها مقارنة رقمين مش مقارنة:
        # ممكن يكونوا اتحسبوا على نصين مختلفين والفرق يبان كأنه فرق صوت.
        script_sha = None
        if a.ep:
            try:
                import vo_manifest as _VM
                script_sha = (_VM._load(a.ep)[0] or {}).get('script_sha256')
            except Exception:  # noqa: BLE001
                script_sha = None
        receipt = {'ref_words': tw, 'errors': te, 'wer': (te / tw) if tw else None,
                   'script_sha256': script_sha, 'num_norm': bool(NUM_NORM),
                   'episode': os.path.basename(a.ep.rstrip('/')) if a.ep else None,
                   'errors_named': ten, 'wer_named': (ten / tw) if tw else None,
                   'worst_line': max((r['wer'] for r in rows if r['wer'] is not None), default=None),
                   'lines': len(rows), 'gate': 'fail' if rc == 3 else 'pass',
                   'max_wer': a.max_wer, 'max_line_wer': a.max_line_wer,
                   'at': time.strftime('%Y-%m-%dT%H:%M:%S'),
                   'model': a.model, 'rows': rows}
        try:
            import json as _j
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            _j.dump(receipt, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        except Exception as e:  # noqa: BLE001
            # الرقم اللي اتقاس وضاع = الحلقة كلها من غير رقم. «تنبيه» مش كفاية:
            # المستدعي بيقرا كود الخروج، فلو الإيصال مش مكتوب لازم يوقف.
            print('GATE: ماقدرتش أكتب إيصال WER في %s: %s — الرقم مش متسجل'
                  % (a.out, e), file=sys.stderr, flush=True)
            return 2
    return None


if __name__ == '__main__':
    sys.exit(main())
