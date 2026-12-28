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
                url = url or "https://quota-router.g2512benz.workers.dev"
        except Exception:
            pass
    if key:
        return {"kind": "groq", "key": key}
    if url and tok:
        return {"kind": "router", "url": url, "token": tok}
    raise SystemExit("مفيش طريقة تفريغ: مفيش مفتاح Groq ومفيش GCE_ROUTER_URL/TOKEN. "
                     "حط GROQ_API_KEY، أو GCE_ROUTER_URL + GCE_ROUTER_TOKEN (توكن الراوتر مش مفتاح المزوّد).")


def transcribe_via(backend, path, model, lang):
    if backend["kind"] == "groq":
        return voice_qc.transcribe_direct(path, backend["key"], model, lang)
    return voice_qc.transcribe_router(path, backend["url"], backend["token"], model, lang)


def transcribe(path, key, model, lang, tries=3, min_interval=0.0):
    """تفريغ مع احترام حد المعدل. Groq على whisper-large-v3 بيدي ١٠ طلبات/دقيقة،
    و429 مش عيب في الصوت — لازم نستنى ونعيد، مش نوقف الريندر ونقول «الفحص واقع».
    الحد بيتقرا من رسالة الـ429 نفسها («try again in 6s») مش من رقم مكتوب في الكود."""
    last = None
    for attempt in range(tries):
        try:
            return voice_qc.transcribe_direct(path, key, model, lang)
        except Exception as e:
            last = e
            msg = str(e)
            if '429' not in msg and 'rate limit' not in msg.lower():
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
        if status == 429:
            m = re.search(r'try again in (\d+(?:\.\d+)?)s', text)
            time.sleep(min((float(m.group(1)) + 1.5) if m else 10 * (attempt + 1), 90))
            continue
        break
    raise last


def concat_vo(ep, man, workdir):
    """يلزق ملفات الصوت بترتيب السطور — النداء الواحد بيقرا الحلقة كلها."""
    lst = os.path.join(workdir, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for e in man["lines"]:
            f.write("file '%s'\n" % os.path.join(os.path.abspath(ep), "vo", e["file"]))
    out = os.path.join(workdir, "ep_concat.wav")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                        "-i", lst, "-ac", "1", "-ar", "24000", out],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(out):
        raise RuntimeError("مش قادر ألزق الصوت: " + (r.stderr or "")[-200:])
    return out


def from_ep_single(ep, model, lang):
    """حلقة كاملة في نداء تفريغ واحد — نفس بوابة السطر، بلا حد المعدل."""
    import vo_manifest as VM
    ok, problems, man = VM.verify(ep)
    if not ok:
        raise SystemExit("الصوت مش موثّق — " + " · ".join(problems)[:300])
    lines, err = VM.spoken_lines(ep)
    if err:
        raise SystemExit(err)
    backend = asr_backend()
    work = tempfile.mkdtemp(prefix="wersc_")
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


def one_pair(ref_text, hyp_text):
    r, h = words(ref_text), words(hyp_text)
    err, ops = edit_ops(r, h)
    return {'ref_words': len(r), 'errors': err,
            'wer': (err / len(r)) if r else None, 'ops': ops,
            'ref': ref_text, 'hyp': hyp_text}


def from_cards(cards_path, audio_path, model, lang, workdir, only_line=None, interval=0.0):
    cards = json.load(open(cards_path, encoding='utf-8'))
    if only_line:
        cards = [c for c in cards if int(c.get('card') or c.get('line') or 0) == only_line]
    wav = os.path.join(workdir, 'full.wav')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', audio_path, '-vn',
                    '-ac', '1', '-ar', '24000', wav], check=True)
    key = None
    try:
        import providers
        key = providers.key('groq')
    except Exception:
        key = os.environ.get('GROQ_API_KEY')
    if not key:
        raise SystemExit('مفيش مفتاح Groq — providers.key("groq") فاضي')
    rows = []
    for c in cards:
        seg = os.path.join(workdir, 'c%s.wav' % c.get('card', len(rows) + 1))
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', wav, '-ss', str(c['start']),
                        '-to', str(c['end']), seg], check=True)
        heard = transcribe(seg, key, model, lang, min_interval=interval)
        # السطر المنطوق هو الـsub (وبيحتوي العنوان جوّاه)؛ العنوان لوحده للكروت اللي ملهاش sub
        ref = c.get('sub') or c.get('title') or ''
        row = one_pair(ref, heard)
        row['card'] = c.get('card')
        rows.append(row)
    return rows


def from_vo(vo_path, ref_text, model, lang):
    """سطر واحد: ملف صوت + نصه المعروف. ده اللي البوابة بتستخدمه سطر-بسطر."""
    key = None
    try:
        import providers
        key = providers.key('groq')
    except Exception:
        key = os.environ.get('GROQ_API_KEY')
    if not key:
        raise SystemExit('مفيش مفتاح Groq — providers.key("groq") فاضي')
    heard = transcribe(vo_path, key, model, lang)
    row = one_pair(ref_text, heard)
    row['card'] = os.path.basename(vo_path)
    return [row]


def from_ep(ep, model, lang, interval=0.0):
    """حلقة كاملة: كل سطر صوت بيتفرّغ ويتقارن بسطره من cards.csv.

    الأرقام هنا على مستوى الحلقة (مئات الكلمات) — وده الرقم اللي ينفع قرار.
    الغلط السطر-بسطر بيتشاف بـ--vo/--line، لأن سطر واحد من ٦٠ بيغرق في المتوسط.
    """
    import vo_manifest as VM
    ok, problems, man = VM.verify(ep)
    if not ok:
        raise SystemExit('الصوت مش موثّق — ' + ' · '.join(problems)[:300])
    lines, err = VM.spoken_lines(ep)
    if err:
        raise SystemExit(err)
    key = None
    try:
        import providers
        key = providers.key('groq')
    except Exception:
        key = os.environ.get('GROQ_API_KEY')
    if not key:
        raise SystemExit('مفيش مفتاح Groq — providers.key("groq") فاضي')
    rows = []
    for e in man['lines']:
        n = int(e['n'])
        heard = transcribe(os.path.join(ep, 'vo', e['file']), key, model, lang, min_interval=interval)
        row = one_pair(lines[n - 1], heard)
        row['card'] = n
        rows.append(row)
    return rows


def report(rows, max_wer=None, as_json=False, max_line_wer=None):
    tot_w = sum(r['ref_words'] for r in rows)
    tot_e = sum(r['errors'] for r in rows)
    wer = (tot_e / tot_w) if tot_w else None
    if as_json:
        print(json.dumps({'rows': rows, 'ref_words': tot_w, 'errors': tot_e,
                          'wer': wer}, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            w = '—' if r['wer'] is None else '%d%%' % round(r['wer'] * 100)
            print('  كارت %-3s %-4s %d/%d  %s' % (r.get('card', '?'), w, r['errors'],
                                                  r['ref_words'], r['ref'][:44]))
            for kind, a, b in r['ops']:
                print('      %-5s %s → %s' % (kind, a or '∅', b or '∅'))
        print('الكلمات الغلط: %d من %d · WER = %s' % (tot_e, tot_w,
                                                    '—' if wer is None else '%.1f%%' % (wer * 100)))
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
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--out', default='', help='ملف إيصال JSON بالنتيجة (يتكتب في سجل الرندر)')
    a = ap.parse_args()
    if a.pairs:
        rows = [one_pair(p['ref'], p['hyp']) for p in json.load(open(a.pairs, encoding='utf-8'))]
    elif a.ep:
        rows = (from_ep(a.ep, a.model, a.lang, a.interval) if a.per_line
                else from_ep_single(a.ep, a.model, a.lang))
    elif a.vo and a.text:
        rows = from_vo(a.vo, a.text, a.model, a.lang)
    elif a.cards and a.audio:
        work = tempfile.mkdtemp(prefix='wer_')
        rows = from_cards(a.cards, a.audio, a.model, a.lang, work, a.line or None, a.interval)
        if not rows:
            raise SystemExit('مفيش كارت بالرقم %s' % a.line)
    else:
        ap.error('محتاج --cards و--audio، أو --vo و--text، أو --pairs')
    rc = report(rows, a.max_wer, a.json, a.max_line_wer)
    if a.out:
        tw = sum(r['ref_words'] for r in rows)
        te = sum(r['errors'] for r in rows)
        receipt = {'ref_words': tw, 'errors': te, 'wer': (te / tw) if tw else None,
                   'worst_line': max((r['wer'] for r in rows if r['wer'] is not None), default=None),
                   'lines': len(rows), 'gate': 'fail' if rc == 3 else 'pass',
                   'model': a.model, 'rows': rows}
        try:
            import json as _j
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            _j.dump(receipt, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        except Exception as e:  # noqa: BLE001
            print('تنبيه: ماقدرتش أكتب الإيصال %s: %s' % (a.out, e), flush=True)
    return rc


if __name__ == '__main__':
    sys.exit(main())
