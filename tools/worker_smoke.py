#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""فحص دخان بعد كل نشر — نداء حقيقي، مش فحص بناء.

`node --check` وبوابة البناء بيمسكوا أخطاء الشكل، ومابيمسكوش متغيّر غير معرّف في
مسار بيتنفّذ وقت الطلب. حصل فعلًا: نسخة اتنشرت وفيها `bump_diag: LAST_BUMP` بعد
ما التعريف اتشال — والبناء عدّى، والعيب ظهر في أول نداء حقيقي.

    python3 tools/worker_smoke.py            # health + script + tts
    python3 tools/worker_smoke.py --stt      # زوّد التفريغ (بيستهلك حد Groq)

كود الخروج: ٠ = كل النداءات ردت · ٣ = نداء فشل · ٢ = مفيش توكن/لينك.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/120.0 Safari/537.36')


def _creds():
    url = (os.environ.get('GCE_ROUTER_URL') or '').strip().rstrip('/')
    tok = (os.environ.get('GCE_ROUTER_TOKEN') or '').strip()
    if not (url and tok):
        try:
            import providers
            url = url or providers.router_url()
            tok = tok or providers.key('quota-router-router-token')
        except Exception:
            pass
    return url, tok


def _call(url, tok, step, payload, timeout=90, want_bytes=False):
    t0 = time.time()
    req = urllib.request.Request(
        url.rstrip('/') + '/step', data=json.dumps(payload).encode(),
        headers={'content-type': 'application/json', 'authorization': 'Bearer ' + tok,
                 'user-agent': UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        prov = r.headers.get('x-gce-provider', '')
        ctype = (r.headers.get('content-type') or '')
    ms = round((time.time() - t0) * 1000)
    if want_bytes:
        return {'step': step, 'ok': len(raw) > 1000, 'bytes': len(raw),
                'provider': prov, 'ms': ms, 'content_type': ctype}
    try:
        j = json.loads(raw)
    except json.JSONDecodeError:
        return {'step': step, 'ok': False, 'why': 'رد مش JSON', 'bytes': len(raw), 'ms': ms}
    return {'step': step, 'ok': bool(j.get('ok')), 'provider': j.get('provider') or prov,
            'ms': ms, 'text': str(j.get('text') or '')[:40],
            'why': j.get('error') or j.get('kind') or ''}


def smoke(url, tok, with_stt=False, timeout=90):
    rows = []
    try:
        with urllib.request.urlopen(urllib.request.Request(
                url.rstrip('/') + '/health', headers={'user-agent': UA}), timeout=20) as r:
            h = json.loads(r.read())
        rows.append({'step': 'health', 'ok': bool(h.get('ok')), 'provider': '',
                     'ms': 0, 'text': 'build %s' % h.get('build'),
                     'unattributed': len(h.get('unattributed') or [])})
    except Exception as e:  # noqa: BLE001
        rows.append({'step': 'health', 'ok': False, 'why': '%s: %s' % (type(e).__name__, e)})
    try:
        rows.append(_call(url, tok, 'script',
                          {'step': 'script', 'input': {'prompt': 'اكتب كلمة واحدة: تم',
                                                       'max_tokens': 8}}, timeout))
    except Exception as e:  # noqa: BLE001
        rows.append({'step': 'script', 'ok': False, 'why': '%s: %s' % (type(e).__name__, e)})
    try:
        rows.append(_call(url, tok, 'tts', {'step': 'tts', 'input': {'text': 'تجربة'}},
                          timeout, want_bytes=True))
    except Exception as e:  # noqa: BLE001
        rows.append({'step': 'tts', 'ok': False, 'why': '%s: %s' % (type(e).__name__, e)})
    if with_stt:
        try:
            rows.append(_call(url, tok, 'stt',
                              {'step': 'stt', 'force_fail': ['cf_whisper', 'gemini_audio'],
                               'input': {'audio_b64': '', 'mime': 'audio/wav',
                                         'model': 'whisper-large-v3', 'language': 'ar'}}, timeout))
        except Exception as e:  # noqa: BLE001
            rows.append({'step': 'stt', 'ok': False, 'why': '%s: %s' % (type(e).__name__, e)})
    return rows


def main():
    ap = argparse.ArgumentParser(description='نداء حقيقي بعد النشر')
    ap.add_argument('--url', default='')
    ap.add_argument('--token', default='')
    ap.add_argument('--stt', action='store_true')
    ap.add_argument('--timeout', type=int, default=90)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    url, tok = a.url, a.token
    if not (url and tok):
        u2, t2 = _creds()
        url, tok = url or u2, tok or t2
    if not (url and tok):
        print('مفيش لينك أو توكن للراوتر — الفحص ماعدّاش', file=sys.stderr)
        return 2
    rows = smoke(url, tok, a.stt, a.timeout)
    bad = [r for r in rows if not r.get('ok')]
    if a.json:
        print(json.dumps({'url': url, 'rows': rows, 'failed': len(bad)}, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print('%-8s %-6s %-14s %5sms  %s' % (r['step'], 'تمام' if r.get('ok') else 'وقع',
                                                 r.get('provider') or '—', r.get('ms') or 0,
                                                 r.get('text') or r.get('why') or ''))
        print('%d نداء · %d وقع' % (len(rows), len(bad)))
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
