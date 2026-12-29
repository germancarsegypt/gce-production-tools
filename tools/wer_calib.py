#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""أرضية الأداة: الرقم من غير مرجع مش رقم.

`wer.py` بيطلع نسبة كلمات غلط. النسبة لوحدها مابتقولش حاجة: ١٢٪ غلط لو الأرضية
٣٪ (الـASR مش فاهم)، و١٢٪ غلط لو الأرضية ١١٪ (الـASR فاهم والصوت فيه مشكلة).
عشان كده بنقيس الأداة على نفسها الأول:

    سكريبت معروف → TTS بنفس الصوت اللي بننشر بيه → نفس الـASR → WER

الرقم اللي بيطلع هو **أرضية**: أي حلقة قريبة منه سليمة، واللي بعيد عنه فيه مشكلة.
القياس بيتم على نفس إعدادات الإنتاج بالحرف: `ar-EG-ShakirNeural` بـ`+0%`، ونفس
فلتر التقليم بتاع `vo_regen.sh`، ونفس الموديل.

    python3 tools/wer_calib.py --lines lexicon/fixed/voice_lines_s166-s190.txt --n 16
    python3 tools/wer_calib.py ... --reuse          # بيعيد القياس على نفس الصوت من غير TTS
    python3 tools/wer.py --ep /tmp/ep4 --floor tools/fixtures/wer_floor.json

بيتحسب مرتين: خام، وبعد ما أسماء المعجم اللي الـASR بيكتبها لاتيني تتحسب صح
(`Kawich` · `Benzine` · `Marwaha` — دي طريقة كتابة مش غلط). الرقم التاني هو
اللي بيحكم، والأول بيتسجل جنبه عشان الفرق يبان.
"""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import wer  # noqa: E402

# نفس فلتر vo_regen.sh بالحرف — الصوت اللي بيتقاس هو الصوت اللي بيتنشر.
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05:"
        "stop_periods=-1:stop_threshold=-45dB:stop_silence=0.20")
VOICE = os.environ.get('GCE_VOICE', 'ar-EG-ShakirNeural')
RATE = os.environ.get('GCE_RATE', '+0%')


def read_lines(path):
    """سطور السكريبت: `id<TAB>نص` أو نص لوحده. بيرجّع [(id, نص)]."""
    out = []
    with open(path, encoding='utf-8-sig') as f:
        for i, raw in enumerate(f, 1):
            s = raw.rstrip('\n')
            # عناوين الأقسام («== s166 ...») مش سطور بتتنطق — لو دخلت في القياس
            # بيبقى الصوت اللي بيتقاس فيه حاجة مش من الحلقة.
            if not s.strip() or s.lstrip().startswith('#') or s.lstrip().startswith('=='):
                continue
            if '\t' in s:
                k, t = s.split('\t', 1)
                out.append((k.strip() or 'l%02d' % i, t.strip()))
            else:
                out.append(('l%02d' % i, s.strip()))
    return out


def pick(lines, n):
    """اختيار موزّع على الملف كله — ثابت في كل تشغيل، مش «أول اللي يلاقيه»."""
    if n <= 0 or n >= len(lines):
        return list(lines)
    if n == 1:
        return [lines[0]]
    idx = sorted({round(i * (len(lines) - 1) / (n - 1)) for i in range(n)})
    return [lines[i] for i in idx]


def _trim(mp3, out):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', mp3, '-af', TRIM,
                        '-ac', '1', '-ar', '24000', out], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(out):
        print('التقليم فشل على %s: %s' % (out, (r.stderr or '')[-160:]), file=sys.stderr); raise SystemExit(2)
    return out


def tts_batch(items, voice, rate, tries=3, concurrency=4):
    """كل السطور مع بعض (٣ في المرة) — نفس إعدادات الإنتاج بالحرف.

    الخدمة بتقفل الاتصال أحيانًا (ConnectionClosedBeforeAudio) — ده مؤقت مش عيب
    في النص، فبنعيد. السطر اللي بيفشل بعد كل المحاولات بيوقف المعايرة: أرضية
    محسوبة على صوت ناقص أسوأ من مفيش أرضية.
    """
    import asyncio
    import edge_tts

    async def one(idx, text, out):
        mp3 = out[:-4] + '.mp3'
        # الصوت اللي نزل قبل كده (تشغيل اتقطع) بيتقليم ويتحسب — مش بنعيد تنزيله.
        if os.path.exists(mp3) and os.path.getsize(mp3) > 1000:
            _trim(mp3, out)
            return idx, True, ''
        for k in range(tries):
            try:
                await edge_tts.Communicate(text, voice, rate=rate).save(mp3)
                if os.path.exists(mp3) and os.path.getsize(mp3) > 1000:
                    _trim(mp3, out)
                    return idx, True, ''
                raise RuntimeError('ملف صغير')
            except Exception as e:  # noqa: BLE001
                last = '%s: %s' % (type(e).__name__, str(e)[:80])
                await asyncio.sleep(2 + 2 * k)
        return idx, False, last

    async def run():
        sem = asyncio.Semaphore(concurrency)

        async def guard(*a):
            async with sem:
                return await one(*a)

        return await asyncio.gather(*[guard(*it) for it in items])

    res = asyncio.run(run())
    bad = [(i, why) for i, ok, why in res if not ok]
    if bad:
        print('TTS فشل على %d سطر: %s' % (len(bad), bad[0][1]), file=sys.stderr); raise SystemExit(2)
    return True


def dur_of(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                        '-of', 'default=nw=1:nk=1', path], capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()), 3)
    except ValueError:
        print('مفيش مدة لـ%s — الصوت مش سليم' % path, file=sys.stderr); raise SystemExit(2)


def concat(wavs, out):
    lst = out + '.txt'
    with open(lst, 'w', encoding='utf-8') as f:
        for w in wavs:
            f.write("file '%s'\n" % os.path.abspath(w))
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0',
                        '-i', lst, '-ac', '1', '-ar', '24000', out],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(out):
        print('مش قادر ألزق الصوت: ' + (r.stderr or '')[-200:], file=sys.stderr); raise SystemExit(2)
    return out


def main():
    ap = argparse.ArgumentParser(description='أرضية WER: نفس الصوت ونفس الـASR على سكريبت معروف')
    ap.add_argument('--lines', default=os.path.join(REPO, 'lexicon', 'fixed',
                                                    'voice_lines_s166-s190.txt'))
    ap.add_argument('--n', type=int, default=16, help='عدد السطور (0 = الكل)')
    ap.add_argument('--voice', default=VOICE)
    ap.add_argument('--rate', default=RATE)
    ap.add_argument('--model', default=None, help='افتراضي: نفس افتراضي voice_qc')
    ap.add_argument('--lang', default='ar')
    ap.add_argument('--out', default=os.path.join(HERE, 'fixtures', 'wer_floor.json'))
    ap.add_argument('--work', default='', help='مجلد الشغل (افتراضي: مؤقت)')
    ap.add_argument('--reuse', action='store_true', help='اقرا الصوت الموجود في --work بدل TTS')
    ap.add_argument('--keep', action='store_true', help='سيب مجلد الشغل')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    model = a.model or __import__('voice_qc').DEFAULT_MODEL

    lines = read_lines(a.lines)
    if not lines:
        print('السكريبت فاضي: %s' % a.lines, file=sys.stderr); raise SystemExit(2)
    picked = pick(lines, a.n)

    work = a.work or tempfile.mkdtemp(prefix='wercal_')
    vo = os.path.join(work, 'vo')
    os.makedirs(vo, exist_ok=True)

    wavs, ids = [], []
    need = []
    for i, (lid, text) in enumerate(picked, 1):
        w = os.path.join(vo, 'cal_%02d.wav' % i)
        wavs.append(w)
        ids.append(lid)
        done = os.path.exists(w) and os.path.getsize(w) > 1000
        mp3 = w[:-4] + '.mp3'
        have_mp3 = os.path.exists(mp3) and os.path.getsize(mp3) > 1000
        if not (a.reuse and (done or have_mp3)):
            need.append((i, text, w))
    if need:
        if not a.json:
            print('TTS: %d سطر بـ%s %s' % (len(need), a.voice, a.rate), flush=True)
        tts_batch(need, a.voice, a.rate)
    # أي mp3 نزل في تشغيل اتقطع بيتقليم دلوقتي — الصوت الموجود مش بيتنزّل تاني
    for w in wavs:
        mp3 = w[:-4] + '.mp3'
        if (not (os.path.exists(w) and os.path.getsize(w) > 1000)
                and os.path.exists(mp3) and os.path.getsize(mp3) > 1000):
            _trim(mp3, w)
    durs = [dur_of(w) for w in wavs]
    if not a.json:
        for (lid, text), d in zip(picked, durs):
            print('  %-14s %5.2fث  %s' % (lid, d, text[:44]), flush=True)

    total = round(sum(durs), 3)
    cat = concat(wavs, os.path.join(work, 'cal_all.wav'))
    if not a.json:
        print('الصوت: %d سطر · %.1f ثانية · %.0f%% كلام' % (len(wavs), total, 100.0), flush=True)

    backend = wer.asr_backend()
    words_ts = wer.transcribe_words(cat, backend, model, a.lang)
    if not words_ts:
        print('التفريغ رجع فاضي — الأرضية مش هتتقاس على صوت فاضي', file=sys.stderr); raise SystemExit(2)

    # حدود كل سطر من مدد الملفات اللي اتلزقت — مش من تخمين
    bounds, acc = [], 0.0
    for (lid, _), d in zip(picked, durs):
        bounds.append((lid, acc, acc + d))
        acc += d
    buckets = {lid: [] for lid, _, _ in bounds}
    for w in words_ts:
        mid = (float(w.get('start', 0)) + float(w.get('end', 0))) / 2.0
        hit = next((lid for lid, x, y in bounds if x <= mid < y), None)
        if hit is None:
            hit = bounds[-1][0] if mid >= bounds[-1][2] else bounds[0][0]
        buckets[hit].append(w.get('word') or '')

    names, names_src = wer.load_names()
    rows = []
    for lid, text in picked:
        row = wer.one_pair(text, ' '.join(buckets[lid]), names)
        row['card'] = lid
        rows.append(row)

    rc = wer.report(rows, None, a.json, None, None, 0.0)
    tw = sum(r['ref_words'] for r in rows)
    te = sum(r['errors'] for r in rows)
    ten = sum(r.get('errors_named', r['errors']) for r in rows)
    receipt = {
        'tool': 'wer_calib',
        'measured_at': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
        'model': model, 'lang': a.lang, 'backend': backend.get('kind'),
        'tts': {'engine': 'edge', 'voice': a.voice, 'rate': a.rate, 'trim': TRIM},
        'script': {'path': os.path.relpath(a.lines, REPO) if a.lines.startswith(REPO) else a.lines,
                   'sha256': hashlib.sha256(open(a.lines, 'rb').read()).hexdigest(),
                   'lines_total': len(lines), 'lines_used': len(picked), 'ids': ids},
        'names_file': os.path.relpath(names_src, REPO) if names_src.startswith(REPO) else names_src,
        'names_count': len(names or ()),
        'seconds': total, 'ref_words': tw,
        'errors': te, 'wer': (te / tw) if tw else None,
        'errors_named': ten, 'wer_named': (ten / tw) if tw else None,
        'latin_names': sum(r.get('latin_names', 0) for r in rows),
        'worst_line': max((r['wer'] for r in rows if r['wer'] is not None), default=None),
        'rows': rows,
    }
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(receipt, f, ensure_ascii=False, indent=1)
    if not a.json:
        print('الأرضية: خام %.1f%% · بعد الأسماء %.1f%% · اتحفظت في %s'
              % ((receipt['wer'] or 0) * 100, (receipt['wer_named'] or 0) * 100, a.out))
    if not a.keep and not a.work:
        import shutil
        shutil.rmtree(work, ignore_errors=True)
    return rc


if __name__ == '__main__':
    sys.exit(main())
