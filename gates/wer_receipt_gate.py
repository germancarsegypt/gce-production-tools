#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة: الفيديو مش بيتنشر من غير رقم فحص صوت مقاس على حلقة كاملة.

main، ٢٨ ديسمبر: «wer.py يشتغل تلقائي على كل حلقة جديدة ويطلع رقمه في التقرير،
وقياس WER على حلقة كاملة (٦٠ سطر ≈ ٦٠٠ كلمة) — الرقم على ١٠ كلمات مش رقم».

الريندر بيكتب الإيصال (`out/<ep>_wer.json`)، وووركفلو الحلقة بيقراه ويعرضه. بس
الرفع مابيسألش عنه خالص: فيديو من غير إيصال — يا إما الفحص اتخطى (`GCE_VOICE_QC=off`)
يا إما الريندر جاي من مسار تاني — كان بيطلع عادي. البوابة دي بتقفل ده.

    wer_receipt_gate.py --file out/ep97_final.mp4 [--out out] [--min-words 300]
    wer_receipt_gate.py --receipt out/ep97_wer.json --file ... [--ep queue/ep97]

**وبصمة النص:** الإيصال بيحمل `script_sha256`، والبوابة بتحسب بصمة النص **الحالية**
بنفس دالة المانيفست (`vo_manifest.script_hash`) وبترفض لو اختلفت. قبل كده: سطر
يتعدّل بعد الريندر، والإيصال القديم يعدّي، والفيديو يطلع برقم مقاس على نص تاني.
`stale` جوّه الإيصال مابيسعفش — اتحسب وقت القياس، مش وقت النشر.

كود الخروج: ٠ مقاس وكافي · ٣ مفيش إيصال أو الرقم مش صالح · ٢ استخدام غلط.

الرفض بيقول إيه الناقص وفين: اسم الفيديو، المسارات اللي دوّر فيها، والرقم اللي
لقاه لو لقى.
"""
import argparse
import json
import os
import sys

MIN_WORDS = 300
MAX_WER = 0.6
SUFFIXES = ('_final', '_shorts', '_publish')


def refuse(msg):
    print('REFUSED: ' + msg)
    return 3


def candidates(path, out_dir, suffix='_wer.json'):
    base = os.path.basename(path)
    stem = base.rsplit('.', 1)[0]
    names = []
    for s in SUFFIXES:
        if stem.endswith(s):
            names.append(stem[:-len(s)])
    names.append(stem)
    seen, out = set(), []
    for n in names:
        p = os.path.join(out_dir, n + suffix)
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def resolve_ep(given, name, queue, video):
    """مجلد الحلقة: صريح، أو بالاسم في queue/ · queue_v6/ · جنب الفيديو."""
    global tried_eps
    tried = []
    if given:
        tried.append(given)
        if os.path.isdir(given):
            tried_eps = tried
            return given
    if name:
        for base in (queue, 'queue_v6', os.path.dirname(os.path.abspath(video)) or '.'):
            p = os.path.join(base, name)
            tried.append(p)
            if os.path.isdir(p):
                tried_eps = tried
                return p
    tried_eps = tried
    return None


def script_sha(ep):
    """بصمة النص الحالية — نفس الدالة اللي المانيفست بيتبني بيها (مكان واحد).

    المسار بيتدوّر عليه مش بيتحسب من `__file__` بس: البوابة بتتنسخ في مجلد حالة
    (زي ما الاختبار بيعمل، وأي نشر)، و`dirname(dirname(__file__))` ساعتها بيشاور
    على مكان مفيهوش `tools/` — فالاستيراد يفشل والنتيجة تبقى «مش قادر» على نص سليم.
    """
    import sys as _s
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [os.environ.get('GCE_TOOLS') or '',
             os.path.join(os.path.dirname(here), 'tools'),
             os.path.join(here, os.pardir, 'tools'),
             os.path.join(os.getcwd(), 'tools')]
    for tools in cands:
        if tools and os.path.isfile(os.path.join(tools, 'vo_manifest.py')):
            if tools not in _s.path:
                _s.path.insert(0, tools)
            break
    try:
        import vo_manifest as VM
        sh, _lines, err = VM.script_hash(ep)
        return None if err else sh
    except Exception:  # noqa: BLE001
        return None


tried_eps = []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', required=True, help='الفيديو النهائي')
    ap.add_argument('--out', default=os.environ.get('GCE_OUT', 'out'), help='مجلد الإيصالات')
    ap.add_argument('--receipt', default='', help='مسار الإيصال صراحةً')
    ap.add_argument('--min-words', type=int, default=int(os.environ.get('GCE_WER_MIN_WORDS', MIN_WORDS)))
    ap.add_argument('--ep', default=os.environ.get('GCE_EP', ''),
                    help='مجلد الحلقة — بيتحسب منه بصمة النص الحالية')
    ap.add_argument('--queue', default=os.environ.get('GCE_QUEUE', 'queue'),
                    help='مكان البحث عن الحلقة لو --ep مش موجود')
    ap.add_argument('--max-wer', type=float, default=float(os.environ.get('GCE_WER_MAX', MAX_WER)))
    a = ap.parse_args()

    if not os.path.isfile(a.file):
        return refuse('الملف مش موجود: %s — البوابة مابتعدّيش على مدخل ناقص' % a.file)

    # تخطّي الفحص المسجّل بيقفل النشر — حتى لو فيه إيصال قديم من رن تاني في نفس
    # المجلد. الإيصال القديم بيبان كأنه قياس للحلقة دي، والتخطّي بيقول إن مفيش
    # قياس حصل في الرن ده. الاتنين مع بعض = الحقيقة هي التخطّي.
    skips = candidates(a.file, a.out, '_wer_skipped.json')
    for sp in skips:
        if os.path.isfile(sp):
            try:
                sk = json.load(open(sp, encoding='utf-8'))
            except Exception:  # noqa: BLE001
                sk = {}
            return refuse('الريندر ده اتخطى فيه فحص الصوت (%s · %s) — الفيديو مش '
                          'مفحوص، والإيصال اللي في المجلد مش من الرن ده. سجّل الصوت '
                          'من جديد أو شغّل الفحص: %s'
                          % (sk.get('reason') or '؟', sk.get('at') or '؟',
                             os.path.basename(sp)))

    if a.receipt:
        found = a.receipt if os.path.isfile(a.receipt) else None
        tried = [a.receipt]
    else:
        tried = candidates(a.file, a.out)
        found = next((p for p in tried if os.path.isfile(p)), None)

    if not found:
        return refuse('مفيش إيصال فحص صوت لـ%s — دوّرت في: %s. '
                      'شغّل: python3 tools/wer.py --ep <مجلد الحلقة> --out %s'
                      % (os.path.basename(a.file), ' · '.join(tried),
                         tried[0] if tried else '<out>/<ep>_wer.json'))

    try:
        d = json.load(open(found, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return refuse('الإيصال مش مقروء (%s): %s' % (found, str(e)[:120]))
    if not isinstance(d, dict):
        return refuse('الإيصال مش كائن JSON: %s' % found)

    rows = d.get('rows') or []
    if not rows:
        return refuse('الإيصال %s مفيهوش سطور — الرقم مش مقاس' % os.path.basename(found))
    live = [r for r in rows if not r.get('stale')]
    if not live:
        return refuse('الإيصال %s: كل السطور قديمة (النص اتغيّر بعد التسجيل) — '
                      'القياس مش على الحلقة الحالية' % os.path.basename(found))

    words = sum(int(r.get('ref_words') or 0) for r in live)
    errs = sum(int(r.get('errors') or 0) for r in live)
    if words < a.min_words:
        return refuse('القياس على %d كلمة في %d سطر، والأرضية %d — رقم على كلمتين مش رقم '
                      '(%s)' % (words, len(live), a.min_words, os.path.basename(found)))

    wer = (errs / words) if words else d.get('wer')
    if wer is None:
        return refuse('الإيصال %s مفيهوش رقم WER' % os.path.basename(found))
    if float(wer) > a.max_wer:
        return refuse('WER %.1f%% فوق السقف %.1f%% (%d كلمة · %d سطر · %s)'
                      % (float(wer) * 100, a.max_wer * 100, words, len(live),
                         os.path.basename(found)))

    # بصمة النص: الرقم لازم يكون مقاس على النص اللي هيتنشر، مش على نص كان موجود
    # وقت الريندر. قبل كده: الإيصال بيتكتب وفيه البصمة، والبوابة مابصمتهاش —
    # فسطر يتعدّل بعد الريندر، والإيصال القديم يعدّي، والفيديو يطلع برقم مقاس على
    # نص تاني. `stale` جوّه الإيصال مابيسعفش: اتحسب وقت القياس مش وقت النشر.
    sha = d.get('script_sha256')
    if not sha:
        return refuse('الإيصال %s مش حامل بصمة النص (script_sha256) — مش عارف الرقم '
                      'ده اتقاس على أي نص. أعد القياس: python3 tools/wer.py --ep <الحلقة> '
                      '--out %s' % (os.path.basename(found), found))
    ep = resolve_ep(a.ep, d.get('episode'), a.queue, a.file)
    if not ep:
        return refuse('مش لاقي مجلد الحلقة «%s» — دوّرت في: %s. من غيره مش أقدر أتأكد إن '
                      'النص ما اتغيّرش بعد القياس (استخدم --ep)'
                      % (d.get('episode') or '؟', ' · '.join(tried_eps)))
    cur = script_sha(ep)
    if cur is None:
        return refuse('مش قادر أقرا نص الحلقة %s — مش أقدر أطابق البصمة' % ep)
    if cur != sha:
        return refuse('نص الحلقة اتغيّر بعد ما الرقم اتقاس: الإيصال على %s والنص الحالي '
                      '%s (%s). أعد القياس على النص الحالي قبل النشر.'
                      % (sha[:12], cur[:12], ep))

    stale = len(rows) - len(live)
    print('OK WER %.1f%% · %d سطر%s · %d كلمة · %s · %s'
          % (float(wer) * 100, len(live), (' (%d قديم)' % stale) if stale else '',
             words, d.get('model') or '—', os.path.basename(found)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
