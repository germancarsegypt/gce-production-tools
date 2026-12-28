"""أوركسترا الموارد: كل خطوة ليها أكتر من مورد، والسلسلة مابتقفش عند أول واحد واقع.

الفكرة: مفيش خطوة في البايب لاين تعتمد على مورد واحد. كل خطوة بتاخد **سلسلة**
بترتيب، وبتنزل للتالي أول ما واحد يفشل، وبترجّع مين اللي خدم فعلاً.

الخطوات:
  text  : router ← groq ← openrouter(free)
  tts   : router(gemini_tts) ← edge-tts (محلي، من غير نت ولا مفتاح)
  stt   : router ← groq(whisper) ← faster-whisper (محلي)

`--health` بيعمل نداء حقيقي صغير لكل مورد (مش «المفتاح موجود») ويطبع جدول
بالوقت والنتيجة. المفتاح اللي مش موجود بيقول «مش متسجل» مش «واقع».

المفاتيح بتتقري من الخزنة وقت التشغيل، ومابتتطبعش ولا بتتكتب في أي ملف.
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

VAULT = '/home/sandbox/.vault'
def router_url():
    """لينك الـworker: البيئة الأول، بعدين ملف إعداد مش متتبَّع. مفيش حساب في الكود.

    اسم حساب القناة مكانه مش في كود في ريبو عام — الكود بيقراه من بره. المكان
    الوحيد للحاجة دي هو الدالة دي؛ أي أداة تانية بتستدعيها.
    """
    u = (os.environ.get('GCE_ROUTER_URL') or '').strip()
    if u:
        return u.rstrip('/')
    for p in (os.path.expanduser('~/.gce/router_url'),
              os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           '.gce', 'router_url')):
        try:
            if os.path.isfile(p):
                v = open(p, encoding='utf-8').read().strip()
                if v:
                    return v.rstrip('/')
        except OSError:
            continue
    return ''


ROUTER = router_url()


UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/120.0 Safari/537.36')


ENV_FOR = {'quota-router-router-token': 'GCE_ROUTER_TOKEN',
           'groq': 'GROQ_API_KEY',
           'openrouter': 'OPENROUTER_API_KEY',
           'huggingface': 'HF_TOKEN',
           'cloudflare': 'CLOUDFLARE_API_TOKEN'}


def key(fragment):
    """اقرا مفتاح من الخزنة باسمه الجزئي. مفيش طباعة ومفيش كتابة."""
    for frag, env in ENV_FOR.items():
        if frag.replace('-', '').replace('_', '') in fragment.replace('-', '').replace('_', ''):
            if os.environ.get(env):
                return os.environ[env].strip()
    want = fragment.replace('-', '').replace('_', '').replace(' ', '').lower()
    for d in glob.glob(os.path.join(VAULT, '*')):
        name = os.path.basename(d).replace('-', '').replace('_', '').lower()
        if want in name:
            p = os.path.join(d, 'password')
            if os.path.exists(p):
                try:
                    with open(p, encoding='utf-8') as f:
                        return f.read().strip()
                except OSError:
                    return None
    return None


def _post(url, data, headers=None, timeout=60):
    # لينك مش متظبّط = '/step' → خطأ شبكة مبهم. الرسالة لازم تقول الحاجة الناقصة.
    if url.startswith('/'):
        raise RuntimeError('لينك الـworker مش متظبّط: حط GCE_ROUTER_URL أو ~/.gce/router_url')
    body = json.dumps(data).encode() if not isinstance(data, bytes) else data
    h = {'Content-Type': 'application/json', 'User-Agent': UA}
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def _get(url, headers=None, timeout=20):
    h = {'User-Agent': UA}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


# ---------------------------------------------------------------- text
def _text_router(prompt, max_tokens):
    tok = key('quota-router-router-token')
    if not tok:
        raise RuntimeError('مفيش مفتاح الراوتر')
    # خطوات الراوتر: script | sources | voice | voice_qc | tts | stt | image |
    # render | qc | schedule | upload. «text» مش موجودة — الاسم الصح script،
    # والرد بيقول مين خدم (provider: gemini).
    st, body = _post(ROUTER.rstrip('/') + '/step',
                     {'step': 'script', 'input': {'prompt': prompt,
                                                  'max_tokens': max_tokens}},
                     {'Authorization': 'Bearer ' + tok})
    d = json.loads(body)
    _LAST_ROUTER[0] = d.get('provider') or d.get('model') or ''
    return d.get('text') or d.get('output') or ''


_MODEL_CACHE = {}
_LAST_ROUTER = ['']


def _pick_model(provider, want, url, headers, free_only=False):
    """اختار موديل من اللي المزود عنده فعلاً، مش من اسم مكتوب في الكود.

    الاسم المكتوب بيموت: llama-3.1-8b-instant كان بيرد 404 النهاردة وهو كان شغال
    قبل كده. الخطوة اللي بتعتمد على اسم موديل بتقف لوحدها من غير ما حد يلمسها.
    """
    if provider in _MODEL_CACHE:
        return _MODEL_CACHE[provider]
    st, body = _get(url, headers)
    live = {m.get('id') for m in json.loads(body).get('data', [])}
    if free_only:
        live = {m for m in live if m.endswith(':free')}
    pick = next((m for m in want if m in live), None)
    if not pick:
        pick = next(iter(sorted(live)), None)
    if not pick:
        raise RuntimeError('مفيش موديل متاح عند %s' % provider)
    _MODEL_CACHE[provider] = pick
    return pick



def _chat(url, headers, model, prompt, max_tokens):
    """نداء محادثة واحد. موديلات التفكير (gpt-oss) بتصرف التوكنز على reasoning
    وبترجّع محتوى فاضي لو السقف صغير — finish_reason=length. بنعيد بسقف أكبر
    بدل ما نفشل، عشان الخطوة ماتقفش بسبب موديل غير اسمه.
    """
    for mt in (max_tokens, max_tokens * 8, 512):
        st, body = _post(url, {'model': model,
                               'messages': [{'role': 'user', 'content': prompt}],
                               'max_tokens': mt}, headers)
        d = json.loads(body)
        ch = (d.get('choices') or [{}])[0]
        text = (ch.get('message') or {}).get('content') or ''
        if text.strip():
            return text
        if ch.get('finish_reason') != 'length':
            break
    raise RuntimeError('رد فاضي (الموديل صرف السقف على التفكير)')


def _text_groq(prompt, max_tokens):
    k = key('groq')
    if not k:
        raise RuntimeError('مفيش مفتاح groq')
    model = _pick_model('groq', ['openai/gpt-oss-20b', 'qwen/qwen3.8-27b',
                                 'openai/gpt-oss-120b'],
                        'https://api.groq.com/openai/v1/models',
                        {'Authorization': 'Bearer ' + k})
    return _chat('https://api.groq.com/openai/v1/chat/completions',
                 {'Authorization': 'Bearer ' + k}, model, prompt, max_tokens)


def _text_openrouter(prompt, max_tokens):
    k = key('openrouter')
    if not k:
        raise RuntimeError('مفيش مفتاح openrouter')
    model = _pick_model('openrouter', ['z-ai/glm-5.3:free', 'nvidia/nemotron-3.5-lightning:free',
                                       'liquid/lfm-3-1.7b:free'],
                        'https://openrouter.ai/api/v1/models',
                        {'Authorization': 'Bearer ' + k}, free_only=True)
    return _chat('https://openrouter.ai/api/v1/chat/completions',
                 {'Authorization': 'Bearer ' + k}, model, prompt, max_tokens)


# ---------------------------------------------------------------- tts
def _tts_router(text, out):
    tok = key('quota-router-router-token')
    if not tok:
        raise RuntimeError('مفيش مفتاح الراوتر')
    st, body = _post(ROUTER.rstrip('/') + '/step',
                     {'step': 'tts', 'input': {'text': text}},
                     {'Authorization': 'Bearer ' + tok}, timeout=120)
    if st != 200 or len(body) < 2000:
        raise RuntimeError('رد الراوتر مش صوت (%d بايت)' % len(body))
    with open(out, 'wb') as f:
        f.write(body)
    return out


def _tts_edge(text, out):
    """محلي بالكامل: edge-tts. من غير مفتاح ومن غير راوتر — آخر خط دفاع."""
    voice = os.environ.get('GCE_VOICE', 'ar-EG-SalmaNeural')
    r = subprocess.run([sys.executable, '-m', 'edge_tts', '--voice', voice,
                        '--text', text, '--write-media', out],
                       capture_output=True, text=True, timeout=180)
    if r.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) < 1000:
        raise RuntimeError('edge-tts فشل: %s' % (r.stderr or '')[:120])
    return out


# ---------------------------------------------------------------- stt
def _stt_router(wav):
    tok = key('quota-router-router-token')
    if not tok:
        raise RuntimeError('مفيش مفتاح الراوتر')
    import base64
    with open(wav, 'rb') as f:
        b64 = base64.b64encode(f.read()).decode()
    st, body = _post(ROUTER.rstrip('/') + '/step',
                     {'step': 'stt', 'input': {'audio_b64': b64}},
                     {'Authorization': 'Bearer ' + tok}, timeout=180)
    d = json.loads(body)
    return d.get('text') or d.get('output') or ''


def _stt_groq(wav):
    k = key('groq')
    if not k:
        raise RuntimeError('مفيش مفتاح groq')
    import mimetypes
    boundary = '----gce%d' % int(time.time() * 1000)
    with open(wav, 'rb') as f:
        audio = f.read()
    parts = []
    parts.append(('--%s\r\nContent-Disposition: form-data; name="model"\r\n\r\n'
                  'whisper-large-v3\r\n' % boundary).encode())
    parts.append(('--%s\r\nContent-Disposition: form-data; name="language"\r\n\r\nar\r\n'
                  % boundary).encode())
    parts.append(('--%s\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
                  'Content-Type: audio/wav\r\n\r\n' % boundary).encode())
    parts.append(audio)
    parts.append(('\r\n--%s--\r\n' % boundary).encode())
    body = b''.join(parts)
    req = urllib.request.Request(
        'https://api.groq.com/openai/v1/audio/transcriptions', data=body,
        headers={'Authorization': 'Bearer ' + k,
                 # من غير UA جرو بيرد 403 — مش المفتاح، الـUA
                 'User-Agent': UA,
                 'Content-Type': 'multipart/form-data; boundary=' + boundary})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read()).get('text', '')


def _stt_local(wav):
    """faster-whisper محلي. آخر خط دفاع لو النت قطع."""
    code = ("import sys,json\nfrom faster_whisper import WhisperModel\n"
            "m=WhisperModel('small',device='cpu',compute_type='int8')\n"
            "s,_=m.transcribe(sys.argv[1],language='ar')\n"
            "print(json.dumps(''.join(x.text for x in s),ensure_ascii=False))\n")
    r = subprocess.run([sys.executable, '-c', code, wav],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError('faster-whisper فشل: %s' % (r.stderr or '')[:120])
    return json.loads(r.stdout.strip().splitlines()[-1])


CHAINS = {
    'text': [('router', _text_router), ('groq', _text_groq), ('openrouter', _text_openrouter)],
    'tts': [('router/gemini_tts', _tts_router), ('edge-tts', _tts_edge)],
    'stt': [('router', _stt_router), ('groq/whisper', _stt_groq), ('faster-whisper', _stt_local)],
}


def run(step, *args, **kw):
    """نفّذ الخطوة على أول مورد شغال. بيرجّع (النتيجة، المورد، سجل المحاولات)."""
    log = []
    # GCE_SKIP=groq,router بيجبر السلسلة تنزل لمورد معين — للاختبار وللتشغيل
    # لما مورد يكون عارف إنه بيحظرنا.
    skip = {x.strip() for x in os.environ.get('GCE_SKIP', '').split(',') if x.strip()}
    for name, fn in CHAINS[step]:
        if any(t in name for t in skip):
            log.append({'provider': name, 'ok': False, 'seconds': 0.0,
                        'error': 'متخطّى بـGCE_SKIP'})
            continue
        t0 = time.time()
        try:
            out = fn(*args, **kw)
            dt = round(time.time() - t0, 1)
            if not out:
                raise RuntimeError('رد فاضي')
            log.append({'provider': name, 'ok': True, 'seconds': dt})
            return out, name, log
        except Exception as e:  # noqa: BLE001 — أي فشل معناه ننزل للتالي
            log.append({'provider': name, 'ok': False,
                        'seconds': round(time.time() - t0, 1),
                        'error': str(e)[:160]})
    return None, None, log


# ---------------------------------------------------------------- health
def health():
    """نداء حقيقي صغير لكل مورد. «المفتاح موجود» مش دليل إنه شغال."""
    rows = []

    def check(name, fn, needs=None):
        if needs and not key(needs):
            rows.append((name, 'مش متسجل', 0.0, 'المفتاح مش في الخزنة'))
            return
        t0 = time.time()
        try:
            detail = fn() or ''
            rows.append((name, 'شغال', round(time.time() - t0, 1), str(detail)[:60]))
        except urllib.error.HTTPError as e:
            state = 'مش مسموح' if e.code in (401, 403) else 'واقع'
            try:
                why = e.read().decode()[:70]
            except Exception:
                why = str(e)
            rows.append((name, state, round(time.time() - t0, 1), why))
        except Exception as e:  # noqa: BLE001
            rows.append((name, 'واقع', round(time.time() - t0, 1), str(e)[:60]))

    def groq_chat():
        return _text_groq('قول: تم', 16).strip()[:20]

    def or_chat():
        return _text_openrouter('قول: تم', 16).strip()[:20]

    def hf_chat():
        # whoami بيعدّي بتوكن مالهوش صلاحية استدلال — الحالة لازم تقيس القدرة
        k = key('huggingface')
        st, body = _post('https://router.huggingface.co/v1/chat/completions',
                         {'model': 'Qwen/Qwen2.5-7B-Instruct',
                          'messages': [{'role': 'user', 'content': 'قل تم'}],
                          'max_tokens': 8}, {'Authorization': 'Bearer ' + k})
        return json.loads(body)['choices'][0]['message']['content'][:20]

    def cf_ai():
        k = key('cloudflare')
        st, body = _get('https://api.cloudflare.com/client/v4/accounts',
                        {'Authorization': 'Bearer ' + k})
        acc = (json.loads(body).get('result') or [{}])[0].get('id')
        st, body = _post('https://api.cloudflare.com/client/v4/accounts/%s/ai/run/'
                         '@cf/meta/llama-3.1-8b-instruct' % acc,
                         {'messages': [{'role': 'user', 'content': 'قل تم'}]},
                         {'Authorization': 'Bearer ' + k})
        return str(json.loads(body).get('result'))[:20]

    def router_script():
        t = _text_router('قل: تم', 16)
        return '%s · %s' % (t.strip()[:12], _LAST_ROUTER[0] or '?')

    def router_tts():
        tmp = '/tmp/_h_tts.mp3'
        _tts_router('أه', tmp)
        return '%d بايت' % os.path.getsize(tmp)

    check('quota-router (tts)', router_tts, 'quota-router-router-token')
    check('quota-router (script→gemini)', router_script, 'quota-router-router-token')
    check('groq (نص)', groq_chat, 'groq')
    check('openrouter (نص)', or_chat, 'openrouter')
    check('huggingface (نص)', hf_chat, 'huggingface')
    check('cloudflare workers-ai', cf_ai, 'cloudflare')
    # المحليين مش محتاجين نت ولا مفتاح — بنتأكد إنهم موجودين فعلاً
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, '-m', 'edge_tts', '--help'],
                           capture_output=True, timeout=60)
        rows.append(('edge-tts (محلي)', 'شغال' if r.returncode == 0 else 'واقع',
                     round(time.time() - t0, 1), 'من غير نت ولا مفتاح'))
    except Exception as e:  # noqa: BLE001
        rows.append(('edge-tts (محلي)', 'واقع', 0.0, str(e)[:60]))
    t0 = time.time()
    try:
        import importlib.util
        ok = importlib.util.find_spec('faster_whisper') is not None
        rows.append(('faster-whisper (محلي)', 'متسطب' if ok else 'مش متسطب',
                     round(time.time() - t0, 1), 'محتاج موديل عند أول استخدام'))
    except Exception as e:  # noqa: BLE001
        rows.append(('faster-whisper (محلي)', 'مش متسطب', 0.0, str(e)[:60]))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--health', action='store_true')
    ap.add_argument('--text', default=None)
    ap.add_argument('--tts', default=None)
    ap.add_argument('--stt', default=None)
    ap.add_argument('--out', default='/tmp/gce_providers')
    ap.add_argument('--max-tokens', type=int, default=40)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    if a.health or not (a.text or a.tts or a.stt):
        rows = health()
        if a.json:
            print(json.dumps([{'provider': p, 'state': s, 'seconds': t, 'detail': d}
                              for p, s, t, d in rows], ensure_ascii=False))
            return 0
        w = max(len(p) for p, *_ in rows)
        print('%-*s  %-10s %6s  %s' % (w, 'المورد', 'الحالة', 'ثانية', 'تفصيل'))
        for p, s, t, d in rows:
            print('%-*s  %-10s %6.1f  %s' % (w, p, s, t, d))
        up = sum(1 for _, s, *_ in rows if s in ('شغال', 'متسطب'))
        blocked = sum(1 for _, s, *_ in rows if s == 'مش مسموح')
        if blocked:
            print('%d مورد مسجل بس مش مسموح بالاستدلال — المفتاح موجود والقدرة لأ' % blocked)
        print('\n%d من %d شغال' % (up, len(rows)))
        return 0 if up else 1

    if a.text:
        out, who, log = run('text', a.text, a.max_tokens)
        print('المورد: %s' % who)
        print(out)
        if not who:
            print('كل السلسلة وقعت:')
            for l in log:
                print('  %s: %s' % (l['provider'], l.get('error')))
            return 1
        return 0

    if a.tts:
        out, who, log = run('tts', a.tts, os.path.join(a.out, 'tts.mp3'))
        if not who:
            for l in log:
                print('  %s: %s' % (l['provider'], l.get('error')))
            return 1
        print('المورد: %s · %s (%d بايت)' % (who, out, os.path.getsize(out)))
        return 0

    if a.stt:
        out, who, log = run('stt', a.stt)
        if not who:
            for l in log:
                print('  %s: %s' % (l['provider'], l.get('error')))
            return 1
        print('المورد: %s' % who)
        print(out)
        return 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
