#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""maestro — المايسترو: دورة واحدة بتقرا الحالة، بتقرر الخطوة الجاية لكل عنصر،
وبتشغّل الأقسام بالترتيب، وبتكتب النتيجة في الوركبوك.

القاعدة اللي بتحكم الملف ده: **المايسترو مش بيعمل شغل بنفسه.** كل قسم بيشتغل جوه
`handoff.Stage` — يعني القاطع والتكرار و`DEAD_LETTER` و`ERROR_LOG` شغالين على كل
قسم لكل عنصر من غير سطر جديد. والبوابات الحقيقية بتتنادى بـ`gate_envelope.run_one`
(نفس اللي في CI)، فالمايسترو مابيعيدش بناء حكم.

الترتيب: research → script → voice → render → publish → analytics.
العنصر بيمشي لحد أول قسم بيرفض؛ الرفض بيتسجل والعنصر بيرجع الدورة اللي بعدها.

    python3 tools/maestro.py cycle --limit 3
    python3 tools/maestro.py cycle --inject-failure voice   # إثبات إن القاطع بيمسك
    python3 tools/maestro.py doctor                        # جدول الأدوات وحالتها
    python3 tools/maestro.py score                         # مين محتاج إيه دلوقتي

الحالة: `GCE_STATE_DIR` (افتراضي `state/`) + الوركبوك (لو `GCE_SHEET_WEBAPP` متظبّط)
+ `queue/` و`schedule/slots.json` في الريبو.

كود الخروج: ٠ الدورة خلصت · ٢ استخدام غلط · ٣ فيه حاجة معلّقة (بس مع `--strict`).
"""
import argparse
import csv
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import lines_io  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
REPO = os.path.dirname(HERE)

import handoff          # noqa: E402
import gate_envelope    # noqa: E402
import providers        # noqa: E402

SECTIONS = ['research', 'script', 'voice', 'render', 'publish', 'analytics']
UA = providers.UA
PY = sys.executable


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def cairo_day():
    return (now_utc() + datetime.timedelta(hours=2)).strftime('%Y-%m-%d')


# ---------------------------------------------------------------- الوركبوك

HEADER_WORDS = {
    'idea_id', 'date', 'date_added', 'source', 'brand', 'topic_working_title',
    'part_numbers_verified', 'status', 'hook_style', 'script_link', 'voice_preset',
    'template_id', 'scheduled_publish', 'video_id', 'priority', 'tool', 'section',
    'cycle_id', 'timestamp', 'type', 'actions_taken', 'tools_used',
    'tools_skipped_why', 'ts', 'note', 'notes', 'reason', 'reason_code',
    'reachable_prod', 'reachable_runner', 'http_status', 'latency_ms', 'tested_at',
    'metric', 'value', 'kpi', 'item_id', 'stage', 'breaker', 'state',
    # مفردات هيدر عربية (التابات المكتوبة بالإيد)
    'المعرف', 'الحالة', 'التاريخ', 'الأداة', 'القسم', 'المصدر', 'الملاحظات',
    'ملاحظات', 'السبب', 'النوع', 'الوقت', 'القيمة', 'العنصر', 'المرحلة',
    'الفكرة', 'العنوان', 'النتيجة',
}


def kpi_counts(rows, today):
    """(scheduled, published) ليوم واحد من صفوف PIPELINE.

    scheduled = كل صف تاريخه النهارده مهما كانت حالته.
    published = بس اللي status بتاعته published.
    """
    todays = [r for r in rows
              if isinstance(r, list) and len(r) > 11 and day_key(r[11]) == today]
    pub = [r for r in todays if len(r) > 6 and str(r[6]).strip().lower() == 'published']
    return len(todays), len(pub)


def is_header_row(row):
    """صف هيدر؟ كلمة من مفردات الهيدر، أو صف كله رموز snake_case فيها _.

    صف بيانات حقيقي (فيه أرقام أو تواريخ أو نصوص عربية) مش هيتشال بالغلط.
    """
    cells = [str(c).strip() for c in (row or []) if str(c).strip()]
    if not cells:
        return False
    if any(c.lower() in HEADER_WORDS for c in cells):
        return True
    if len(cells) >= 2 and any('_' in c for c in cells) and all(
            re.fullmatch(r'[a-z][a-z0-9_]*', c) for c in cells):
        return True
    return False


def day_key(v):
    """يوم من قيمة خلية: نص ISO، أو ISO بتوقيت، أو رقم سيريال شيتس. فاضي = ''.

    الجسر بيرجّع خلايا التاريخ كـDate فبتوصل "2026-12-30T00:00:00.000Z"،
    ولو الخلية رقم بترجع 46386 — الاتنين لازم يتقارنوا بنفس الصيغة.
    """
    if v is None:
        return ''
    s = str(v).strip()
    if not s:
        return ''
    m = re.match(r'(\d{4}-\d{2}-\d{2})', s)
    if m:
        return m.group(1)
    if re.fullmatch(r'\d{5}(\.\d+)?', s):
        base = datetime.date(1899, 12, 30)
        return (base + datetime.timedelta(days=int(float(s)))).isoformat()
    return s


class Workbook(object):
    """الوركبوك من برّه: Web App على Apps Script. مفيش مفتاح Google في الريبو.

    لو `GCE_SHEET_WEBAPP` مش متظبّط، الشغل بيكمل على مرآة محلية في `state/workbook/`
    — والسبب بيتكتب في السجل بدل ما الكتابة تبان ناجحة وهي مروحة في الهوا.
    """

    def __init__(self, state_dir):
        self.url = (os.environ.get('GCE_SHEET_WEBAPP') or '').strip()
        self.key = (os.environ.get('GCE_SHEET_KEY') or '').strip()
        self.dir = os.path.join(state_dir, 'workbook')
        os.makedirs(self.dir, exist_ok=True)
        self.note = '' if self.url else 'الوركبوك مش موصول: GCE_SHEET_WEBAPP مش متظبّط'

    @property
    def live(self):
        return bool(self.url)

    def _call(self, payload, timeout=45):
        if not self.live:
            return None
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(self.url, data=body, headers={
            'Content-Type': 'application/json', 'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode('utf-8'))

    def _mirror(self, sheet):
        return os.path.join(self.dir, '%s.jsonl' % sheet)

    def read(self, sheet, limit=400):
        """بيرجّع صفوف (قايمة قوايم). فاضي = مقروء وفاضي مش «مش قادر أقرا»."""
        if self.live:
            try:
                d = self._call({'key': self.key, 'op': 'read', 'sheet': sheet,
                                'limit': limit}) or {}
                if d.get('ok'):
                    return d.get('values') or []
                self.note = 'قراية %s فشلت: %s' % (sheet, d.get('error') or '؟')
            except Exception as e:  # noqa: BLE001
                self.note = 'قراية %s فشلت: %s' % (sheet, str(e)[:120])
            return []
        p = self._mirror(sheet)
        if not os.path.isfile(p):
            return []
        out = []
        with open(p, encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        return out[-limit:]

    def read_rows(self, sheet, limit=400):
        """قراية جدول: بتشيل صف الهيدر لو موجود، وبترجّع صفوف بيانات بس.

        القاعدة واحدة لكل التابات: أي تاب بيتقرا كجدول يعدّي من هنا، فتاب جديد
        بكرة مش هيعيد غلط «الهيدر بقى عنصر».
        """
        out = []
        for row in self.read(sheet, limit=limit):
            if not isinstance(row, list):
                continue
            if not [c for c in row if str(c).strip()]:
                continue
            out.append(row)
        if out and is_header_row(out[0]):
            out = out[1:]
        return out

    def append(self, sheet, rows):
        rows = [list(r) for r in rows if r]
        if not rows:
            return 0
        if self.live:
            try:
                d = self._call({'key': self.key, 'op': 'append', 'sheet': sheet,
                                'rows': rows}) or {}
                if d.get('ok'):
                    return int(d.get('written') or len(rows))
                self.note = 'كتابة %s فشلت: %s' % (sheet, d.get('error') or '؟')
                return 0
            except Exception as e:  # noqa: BLE001
                self.note = 'كتابة %s فشلت: %s' % (sheet, str(e)[:120])
                return 0
        with open(self._mirror(sheet), 'a', encoding='utf-8') as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + '\n')
        return len(rows)

    def upsert(self, sheet, key_col, key_val, values):
        """صف واحد لكل مفتاح: بيحدّث الموجود ويكتب جديد لو مفيش."""
        if self.live:
            try:
                d = self._call({'key': self.key, 'op': 'upsert', 'sheet': sheet,
                                'key_col': key_col, 'key': str(key_val),
                                'values': list(values)}) or {}
                if d.get('ok'):
                    return d.get('mode') or 'ok'
                self.note = 'تحديث %s فشل: %s' % (sheet, d.get('error') or '؟')
                return ''
            except Exception as e:  # noqa: BLE001
                self.note = 'تحديث %s فشل: %s' % (sheet, str(e)[:120])
                return ''
        # مرآة: بنكتب سطر جديد بنفس المفتاح، والقراءة بتاخد الأخير
        with open(self._mirror(sheet), 'a', encoding='utf-8') as fh:
            fh.write(json.dumps({'__key__': key_val, '__values__': list(values)},
                                ensure_ascii=False) + '\n')
        return 'mirror'

    def update_row(self, sheet, key_col, key_val, fields):
        if not self.live:
            return 'mirror'
        try:
            d = self._call({'key': self.key, 'op': 'update', 'sheet': sheet,
                            'key_col': key_col, 'key': str(key_val),
                            'fields': fields}) or {}
            if d.get('ok'):
                return 'updated'
            self.note = 'تحديث صف %s فشل: %s' % (sheet, d.get('error') or '؟')
        except Exception as e:  # noqa: BLE001
            self.note = 'تحديث صف %s فشل: %s' % (sheet, str(e)[:120])
        return ''


# ---------------------------------------------------------------- سجل الأدوات

def _probe_router():
    tok = providers.key('quota-router-router-token')
    if not tok:
        return 'مش موصول', 'GCE_ROUTER_TOKEN مش في البيئة'
    if not providers.ROUTER:
        return 'مش موصول', 'GCE_ROUTER_URL مش متظبّط'
    try:
        st, body = providers._get(providers.ROUTER + '/health',
                                  {'Authorization': 'Bearer ' + tok}, timeout=25)
        d = json.loads(body)
        up = d.get('ok', True)
        return ('شغال' if up else 'واقع'), 'health: %s' % json.dumps(
            {k: v for k, v in list(d.items())[:4]}, ensure_ascii=False)[:90]
    except Exception as e:  # noqa: BLE001
        return 'واقع', str(e)[:90]


def _probe_groq():
    k = providers.key('groq')
    if not k:
        return 'مش موصول', 'GROQ_API_KEY مش في البيئة'
    try:
        st, body = providers._get('https://api.groq.com/openai/v1/models',
                                  {'Authorization': 'Bearer ' + k}, timeout=25)
        n = len(json.loads(body).get('data') or [])
        return 'شغال', '%d موديل' % n
    except Exception as e:  # noqa: BLE001
        return 'واقع', str(e)[:90]


def _probe_cloudflare():
    k = providers.key('cloudflare')
    if not k:
        return 'مش موصول', ('CLOUDFLARE_API_TOKEN مش في البيئة — Workers AI بيوصل '
                            'من طريق الراوتر لما Gemini/Groq يقعوا')
    try:
        st, body = providers._get('https://api.cloudflare.com/client/v4/accounts',
                                  {'Authorization': 'Bearer ' + k}, timeout=25)
        return 'شغال', 'الحساب موصول'
    except Exception as e:  # noqa: BLE001
        return 'واقع', str(e)[:90]


def _probe_hf():
    k = providers.key('huggingface')
    if not k:
        return 'مش موصول', 'HF_TOKEN مش في البيئة — الأرشيف على HF مش بيتكتب من هنا'
    return 'متسجل', 'التوكن موجود (الأرشيف بس، مش استدلال)'


def _probe_edge():
    try:
        r = subprocess.run([PY, '-m', 'edge_tts', '--help'], capture_output=True, timeout=60)
        return ('شغال' if r.returncode == 0 else 'واقع'), 'محلي، من غير نت ولا مفتاح'
    except Exception as e:  # noqa: BLE001
        return 'واقع', str(e)[:80]


def _probe_ffmpeg():
    try:
        r = subprocess.run(['ffmpeg', '-version'], capture_output=True, timeout=30)
        return ('شغال' if r.returncode == 0 else 'واقع'), 'الرندر على الـrunner'
    except Exception as e:  # noqa: BLE001
        return 'واقع', str(e)[:80]


def _probe_yt():
    if os.environ.get('GCE_YT_REFRESH_TOKEN'):
        return 'متسجل', 'مفاتيح الرفع في البيئة'
    p = os.path.expanduser('~/.gce/yt_creds.json')
    if os.path.isfile(p):
        return 'متسجل', 'ملف مفاتيح بره الريبو'
    return 'مش موصول', 'مفيش مفاتيح يوتيوب (GCE_YT_* أو ~/.gce/yt_creds.json)'


# كل أداة: (الاسم، القسم، الفحص، السبب لو مش موصولة). المدفوع والميت بيتكتب سببه
# مرة واحدة هنا، فمفيش أداة بتفضل معلّقة في الرف من غير جواب.
REGISTRY = [
    ('quota-router (gemini script + gemini_tts)', 'research/script/voice', _probe_router, ''),
    ('groq (نص + تفريغ whisper)', 'script/voice', _probe_groq, ''),
    ('cloudflare workers-ai (نص بديل)', 'script', _probe_cloudflare, ''),
    ('huggingface (أرشيف)', 'publish', _probe_hf, ''),
    ('edge-tts (محلي)', 'voice', _probe_edge, ''),
    ('ffmpeg (رندر)', 'render', _probe_ffmpeg, ''),
]
# أدوات بتتكتب حالتها بالسبب من غير فحص: إما مدفوعة أو ميتة أو محتاجة حاجة مش موجودة.
DEAD = [
    # الرفع مش شغل المايسترو: الناشر واحد بالفعل وبيدير الكوتة. لو المايسترو رفع
    # كمان، يبقى اتنين بيرفعوا على نفس القناة — كوتة بتتصادم وفيديو بيتنشر مرتين.
    # حدّ المايسترو: بحث → سكربت → صوت → رندر → حزمة جاهزة. (٣٠ ديسمبر)
    ('youtube upload api', 'publish', 'مقصود بره المايسترو',
     'الرفع للناشر بتاع صاحب الحساب، مش للمايسترو — ناشر واحد بس على القناة عشان '
     'الكوتة ماتتصادمش والفيديو مايتنشرش مرتين. مش مفاتيح ناقصة: قرار.'),
    ('kaggle (رندر)', 'render', 'مش موصول',
     'Kaggle طلب صورة بطاقة/جواز على خدمة تحقق تالتة — محمد رفض. مفيش توكن Kaggle في الريبو.'),
    ('lightning ai (شغل طويل)', 'render', 'ميت',
     'Lightning بيرفض أرقام مصر — التسجيل مستحيل من الحساب ده.'),
    ('modal (رندر/دفعات)', 'render', 'مدفوع', 'مدفوع بالساعة — ممنوع بسقف الصفر.'),
    ('deepinfra (استدلال)', 'script', 'مدفوع', 'مدفوع بالتوكن — ممنوع بسقف الصفر.'),
    ('replicate (موديلات)', 'render', 'مدفوع', 'مدفوع بالثانية — ممنوع بسقف الصفر.'),
    ('together ai (استدلال)', 'script', 'مدفوع', 'محتاج كارت/رصيد — ممنوع بسقف الصفر.'),
    ('elevenlabs (صوت)', 'voice', 'مدفوع', 'الفري تير بيحظر الاستخدام التجاري، والمدفوع ممنوع.'),
    ('openrouter (نص)', 'script', 'محدود',
     '429 من عندهم في آخر فحص — بيفضل آخر حل في السلسلة عشان ميكسرش الدورة.'),
    ('n8n على Railway', 'orchestration', 'بينتهي',
     'التراي بيخلص بعد ٢٤ يوم — عشان كده المايسترو على GitHub Actions مش عليه.'),
]


def doctor(ctx):
    """جدول واحد: كل أداة وحالتها وسببها. الفحص حقيقي، والسبب مكتوب."""
    rows = []
    for name, section, probe, why in REGISTRY:
        if ctx.offline:
            state, detail = 'مش متفحص', 'offline'
        else:
            try:
                state, detail = probe()
            except Exception as e:  # noqa: BLE001
                state, detail = 'واقع', str(e)[:80]
        rows.append({'tool': name, 'section': section, 'state': state,
                     'detail': why or detail, 'probed': not ctx.offline})
    for name, section, state, why in DEAD:
        rows.append({'tool': name, 'section': section, 'state': state,
                     'detail': why, 'probed': True})
    return rows


# ---------------------------------------------------------------- العناصر

def _read_csv(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding='utf-8-sig', newline='') as fh:
        return list(csv.DictReader(fh))


def _write_csv(path, rows, fields):
    with open(path, 'w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, '') for k in fields})


def _lines_of(ep):
    p = os.path.join(ep, 'lines.txt')
    if not os.path.isfile(p):
        return []
    return [l.strip() for l in open(p, encoding='utf-8') if l.strip()]


def _vo_ready(ep):
    d = os.path.join(ep, 'vo')
    if not os.path.isfile(os.path.join(d, 'manifest.json')):
        return False
    return bool([f for f in os.listdir(d) if f.endswith('.wav')]) if os.path.isdir(d) else False


def _rendered(ep):
    out = os.path.join(REPO, 'out', os.path.basename(ep))
    if not os.path.isdir(out):
        return False
    return bool([f for f in os.listdir(out) if f.endswith('.mp4')])


def discover(repo, wb, ctx):
    """العناصر: مجلدات `queue/` + صفوف `PIPELINE` اللي لسه مش منشورة."""
    items = {}
    q = os.path.join(repo, 'queue')
    if os.path.isdir(q):
        for name in sorted(os.listdir(q)):
            d = os.path.join(q, name)
            if os.path.isdir(d) and not name.startswith('.'):
                items[name] = {'id': name, 'dir': d, 'from': 'queue', 'status': ''}
    for row in wb.read_rows('PIPELINE'):
        if not isinstance(row, dict) and not isinstance(row, list):
            continue
        if isinstance(row, dict) and '__key__' in row:
            row = row['__values__']
        if not isinstance(row, list) or not row:
            continue
        idea = str(row[0] or '').strip()
        status = str(row[6] if len(row) > 6 else '').strip().lower()
        if not idea or status in ('published', 'blocked', 'killed'):
            continue
        if idea not in items:
            d = os.path.join(q, idea)
            items[idea] = {'id': idea, 'dir': d if os.path.isdir(d) else '',
                           'from': 'sheet', 'status': status,
                           'topic': str(row[4] if len(row) > 4 else '')}
    return list(items.values())


def next_section(item):
    """الخطوة الجاية من الواقع على الديسك، مش من عمود حالة حد كتبه بإيده."""
    ep = item['dir']
    if not ep or not os.path.isdir(ep):
        return 'research'
    src = _read_csv(os.path.join(ep, 'sources.csv'))
    if not src or any(not (r.get('ar') or '').strip() for r in src):
        return 'research'
    if not _lines_of(ep):
        return 'script'
    if not _vo_ready(ep):
        return 'voice'
    if not _rendered(ep):
        return 'render'
    if not os.path.isfile(os.path.join(ep, 'publish_pack.json')):
        return 'publish'
    return 'analytics'


# ---------------------------------------------------------------- الأقسام

# بعض المواقع بتحظر UA المتصفح وبتسمح لـcurl (mercedes-benz-publicarchive مثلًا:
# 403 للمتصفح و200 لـcurl). فبنجرّب الاتنين بدل ما نزوّد الـtimeout — الأداة
# اللي في مسار الوصول هي اللي بتتغيّر، مش الصبر.
UA_FALLBACKS = (UA, 'curl/8.5.0')


def _get(url, timeout=25):
    last = None
    for ua in UA_FALLBACKS:
        req = urllib.request.Request(url, headers={'User-Agent': ua,
                                                   'Accept-Language': 'en,ar;q=0.8'})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(400000).decode('utf-8', 'ignore')
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 403:
                continue
            raise
    raise last


def strip_html(raw):
    """نص منزوع الوسوم — للقراية والموديل بس، مش للتحقق."""
    raw = re.sub(r'(?is)<(script|style|noscript)[^>]*>.*?</\1>', ' ', raw or '')
    text = re.sub(r'(?s)<[^>]+>', ' ', raw)
    return re.sub(r'\s+', ' ', text).strip()


def _fetch_raw(url, timeout=25):
    """الخام زي ما جه من الشبكة — ده اللي الاقتباس بيتقص منه والبوابة بتقارن بيه."""
    return _get(url, timeout=timeout)


def _fetch(url, timeout=25):
    return strip_html(_fetch_raw(url, timeout=timeout))


def _llm(prompt, max_tokens=700):
    """نص من السلسلة: router(gemini) ← groq ← openrouter. بيرجّع (نص، مين خدم)."""
    out, who, log = providers.run('text', prompt, max_tokens)
    if not out:
        raise RuntimeError('كل السلسلة وقعت: ' + ' · '.join(
            '%s:%s' % (l['provider'], l.get('error', '')) for l in log)[:300])
    return out, who


def pick_quote(page, hint='', lo=40, hi=260):
    """جملة موجودة حرفيًا في النص — قص ولزق، مش إعادة كتابة.

    بيرجّع (الجملة، البداية، النهاية) أو ('', 0, 0). الجملة بتتأكد بـsubstring
    على النص المحفوظ قبل ما ترجع، فمستحيل تطلع جملة مش موجودة.
    """
    words = {w.lower() for w in re.findall(r'[A-Za-z][A-Za-z0-9\-]{2,}', hint or '')}
    junk = ('copy short link', 'facebook', 'linkedin', 'xing', 'cookie', '©',
            'newsletter', 'privacy policy', 'all rights reserved')
    best, best_score = ('', 0, 0), -99
    for mt in re.finditer(r'[^.!?\n]{%d,%d}[.!?]' % (lo, hi), page or ''):
        s = mt.group(0).strip()
        if not s or s not in page:
            continue
        low = s.lower()
        if any(j in low for j in junk):
            continue
        score = 2 * sum(1 for w in words if w in low)
        if re.search(r'\b(1[89]\d{2}|20\d{2})\b', s):
            score += 1          # جملة فيها سنة = معلومة، مش واجهة
        if score > best_score:
            best, best_score = (s, mt.start(), mt.end()), score
    return best


def required_terms(line_text, terms_path=None):
    """الأرقام والأسماء اللي لازم تظهر في الصياغة العربية (نفس فحص البوابة)."""
    try:
        import source_gate
    except Exception:  # noqa: BLE001
        return [], []
    path = terms_path or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      'terms_ar.txt')
    terms = source_gate.load_terms(path)
    if not terms:
        return [], []
    return source_gate.compare(line_text or '', '', terms)[0], \
        source_gate.compare(line_text or '', '', terms)[1]


def sec_research(item, ctx):
    """بحث: كل مصدر بيتقري، ويتكتب له `ar` (صياغة عربية) و`quote_en`، وبعدها البوابة تحكم."""
    ep = item['dir']
    if not ep or not os.path.isdir(ep):
        return {'status': 'blocked', 'checks': {'episode_dir': False},
                'reasons': ['مفيش مجلد حلقة لـ%s — مفيش حاجة تتقرا' % item['id']]}
    path = os.path.join(ep, 'sources.csv')
    rows = _read_csv(path)
    if not rows:
        return {'status': 'blocked', 'checks': {'sources_rows': False},
                'reasons': ['مفيش sources.csv أو فاضي — السطر من غير مصدر مش منشور']}
    fields = list(rows[0].keys())
    for f in ('ar', 'quote_en', 'quote_start', 'quote_end', 'quote_sha256',
              'read_by', 'read_at'):
        if f not in fields:
            fields.append(f)
    used, filled = [], 0
    for r in rows:
        if (r.get('ar') or '').strip() and (r.get('quote_en') or '').strip():
            continue
        if ctx.offline:
            return {'status': 'blocked', 'checks': {'ar_filled': False},
                    'reasons': ['offline: مفيش قراية للمصادر ولا موديل يكتب ar']}
        # لو الرنر مش قادر يوصل للمصدر (شبكة/حظر IP)، بنقرا نسخة محفوظة جوه الحلقة.
        # النسخة بتتعمل من جهاز بيوصل للمصدر بـtools/snapshot_source.py.
        snapdir = os.path.join(ep, 'sources')
        line_no = r.get('line') or '1'
        snap_txt = os.path.join(snapdir, '%s.txt' % line_no)
        snap_html = os.path.join(snapdir, '%s.html' % line_no)
        raw = ''
        page = ''
        try:
            raw = _fetch_raw(r.get('url') or '')
            page = strip_html(raw)
            # النسخة بتتسجل **دايمًا** (مش لما الشبكة تفشل بس): نجاح الشبكة متغير.
            try:
                os.makedirs(snapdir, exist_ok=True)
                with open(snap_html, 'w', encoding='utf-8') as fh:
                    fh.write(raw)
                with open(snap_txt, 'w', encoding='utf-8') as fh:
                    fh.write(page)
                with open(os.path.join(snapdir, '%s.json' % line_no), 'w',
                          encoding='utf-8') as fh:
                    json.dump({'url': r.get('url') or '', 'http_status': 200,
                               'bytes': len(raw),
                               'text_sha256': hashlib.sha256(page.encode('utf-8')).hexdigest(),
                               'raw_sha256': hashlib.sha256(raw.encode('utf-8')).hexdigest(),
                               'fetched_at': handoff.iso(now_utc()),
                               'tool': 'maestro._fetch_raw'}, fh, ensure_ascii=False, indent=1)
                used.append('research:snapshot-saved')
            except OSError as e:  # noqa: BLE001
                used.append('research:snapshot-failed:%s' % str(e)[:40])
        except Exception as e:  # noqa: BLE001
            if os.path.isfile(snap_html) or os.path.isfile(snap_txt):
                with open(snap_html if os.path.isfile(snap_html) else snap_txt,
                          encoding='utf-8') as fh:
                    raw = fh.read()
                page = strip_html(raw) if os.path.isfile(snap_html) else raw
                used.append('research:snapshot')
            else:
                return {'status': 'blocked', 'checks': {'source_fetch': False},
                        'reasons': ['مصدر السطر %s مش مقروء: %s' % (r.get('line'), str(e)[:120])],
                        'notes': ['المصدر: %s' % (r.get('url') or ''),
                                  'مفيش نسخة محفوظة: %s' % snap_txt]}
        # السطر اللي البوابة بتقارن بيه هو اللي في lines.txt (بعد شيل العناوين)،
        # مش عمود text في sources.csv. لو الاتنين اختلفوا، اللي بيكتب بيعدّي
        # والبوابة بترفض — فشل متأخر كان ممكن يتلقط هنا. تمثيل واحد للاتنين.
        line_text = r.get('text') or ''
        try:
            lp = os.path.join(ep, 'lines.txt')
            if os.path.isfile(lp):
                _ls = lines_io.read_lines(lp)
                _n = int(str(r.get('line') or '1').strip())
                if 1 <= _n <= len(_ls):
                    line_text = _ls[_n - 1]
        except (ValueError, OSError, TypeError):
            pass
        miss_nums, miss_names = required_terms(line_text)
        must = ' · '.join([str(x) for x in miss_nums] + list(miss_names))
        prompt = ('اقرا النص ده من صفحة مصدر، وبعدين رجّع JSON بس من غير أي كلام حواليه:\n'
                  '{"ar": "<إعادة صياغة عربية للمعلومة اللي السطر بيقولها، ٨–٢٠ كلمة>"}\n\n'
                  'شرط إلزامي: الصياغة العربية لازم تحتوي نفس الأرقام والأسماء دي بالحرف%s\n\n'
                  'السطر: %s\n\nالنص:\n%s'
                  % ((': ' + must) if must else ' (لو السطر فيه أرقام أو أسماء فنية)',
                     line_text, page[:6000]))
        try:
            out, who = _llm(prompt)
            used.append('research:%s' % who)
            m = re.search(r'\{.*\}', out, re.S)
            d = json.loads(m.group(0)) if m else {}
        except Exception as e:  # noqa: BLE001
            return {'status': 'failed', 'checks': {'llm_ar': False},
                    'reasons': ['الموديل مارجّعش صياغة عربية: %s' % str(e)[:160]]}
        if not (d.get('ar') or '').strip():
            return {'status': 'blocked', 'checks': {'ar_filled': False},
                    'reasons': ['رد الموديل مفيهوش ar للسطر %s' % r.get('line')]}
        ar_text = d.get('ar', '').strip()
        # الشرط عند اللي بيكتب: لو الصياغة مافيهاش الأرقام/الأسماء، بنطلب مرة
        # تانية بالمفقود بالاسم، وبعدها بنفشل هنا — مش عند البوابة.
        for attempt in (1, 2):
            mn, mi = required_terms(line_text)
            have = ar_text
            miss_n = [x for x in mn if str(x) not in have]
            miss_i = [x for x in mi if x not in have]
            if not miss_n and not miss_i:
                break
            if attempt == 2:
                return {'status': 'failed', 'checks': {'ar_has_terms': False},
                        'reasons': ['الصياغة العربية ناقصة: %s' % ' · '.join(
                            [str(x) for x in miss_n] + miss_i)],
                        'tools_used': used}
            try:
                out2, who2 = _llm(
                    'أعد صياغة السطر ده بالعربي في ٨–٢٠ كلمة، ولازم تحتوي حرفيًا على: %s\n'
                    'السطر: %s\nرجّع JSON بس: {"ar": "..."}'
                    % (' · '.join([str(x) for x in miss_n] + miss_i), line_text), 300)
                used.append('research:%s' % who2)
                m2 = re.search(r'\{.*\}', out2, re.S)
                d2 = json.loads(m2.group(0)) if m2 else {}
                ar_text = (d2.get('ar') or ar_text).strip()
            except Exception:  # noqa: BLE001
                break
        r['ar'] = ar_text
        # الاقتباس بيتقص من النص نفسه، ويتأكد إنه موجود حرفيًا قبل الحفظ.
        # الاقتباس من النص المنزوع الوسوم — ونفس الدالة بالظبط هي اللي البوابة
        # بتستخدمها على اللي بتنزّله، فالتمثيل واحد. الـhash بيتسجل على الخام
        # عشان نعرف الاقتباس بتاع أنهي نسخة من الصفحة.
        quote, qs, qe = pick_quote(page,
                                   line_text + ' ' + (item.get('topic') or ''))
        # الـhash على **النص المنزوع** — نفس التمثيل اللي البوابة بتقارن بيه.
        # البايتات الخام بتختلف بين curl وurllib على نفس الصفحة، فمش مقياس.
        r['quote_sha256'] = hashlib.sha256(page.encode('utf-8')).hexdigest()
        if not quote:
            return {'status': 'failed', 'checks': {'quote_from_text': False},
                    'reasons': ['مفيش جملة في النص تصلح اقتباس للسطر %s' % r.get('line')]}
        r['quote_en'] = quote
        r['quote_start'] = qs
        r['quote_end'] = qe
        r['read_by'] = 'maestro:' + (who or '')
        r['read_at'] = handoff.iso(now_utc())
        filled += 1
    if filled:
        _write_csv(path, rows, fields)
    env = gate_envelope.run_one('source', ep, ctx.cycle, item['id'], ctx.state_dir,
                                from_stage='research',
                                extra=['--check-http', '--verify-quote'])
    ok = handoff.may_advance(env)
    return {'status': 'ok' if ok else 'blocked',
            'checks': {'ar_filled': True, 'gate_source': ok},
            'reasons': [] if ok else (env.get('reasons') or ['بوابة المصدر رفضت'])[:4],
            'artifact': path, 'tools_used': used, 'confidence': 0.9 if ok else 0.4,
            'notes': ['مصادر: %d · اتكتب لها ar: %d' % (len(rows), filled)]}


def sec_script(item, ctx):
    """سكربت: السطور لازم تكون موجودة؛ ولو فيه claims.txt البوابة بتحكم عليه."""
    ep = item['dir']
    lines = _lines_of(ep) if ep else []
    if not lines and not ctx.offline and item.get('topic'):
        prompt = ('اكتب ٣ سطور عربية مصرية قصيرة (٦–١٢ كلمة للسطر) عن: %s. '
                  'كل سطر في سطر لوحده، من غير ترقيم ولا شرح.' % item['topic'])
        try:
            out, who = _llm(prompt, 300)
        except Exception as e:  # noqa: BLE001
            return {'status': 'failed', 'checks': {'llm_script': False},
                    'reasons': ['توليد السطور فشل: %s' % str(e)[:160]]}
        os.makedirs(ep, exist_ok=True)
        lines = [l.strip() for l in out.splitlines() if l.strip()][:6]
        with open(os.path.join(ep, 'lines.txt'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines) + '\n')
        return {'status': 'ok', 'checks': {'lines_present': True, 'lines_from_llm': True},
                'artifact': os.path.join(ep, 'lines.txt'), 'tools_used': ['script:%s' % who],
                'confidence': 0.8, 'notes': ['%d سطر اتولّدوا' % len(lines)]}
    if not lines:
        return {'status': 'blocked', 'checks': {'lines_present': False},
                'reasons': ['مفيش lines.txt فاضي/ناقص — مفيش سكربت']}
    checks = {'lines_present': True}
    reasons, notes = [], []
    claims = os.path.join(ep, 'claims.txt')
    if os.path.isfile(claims):
        env = gate_envelope.run_one('claims', ep, ctx.cycle, item['id'], ctx.state_dir,
                                    from_stage='script')
        checks['gate_claims'] = handoff.may_advance(env)
        if not checks['gate_claims']:
            reasons += (env.get('reasons') or ['بوابة الادعاءات رفضت'])[:3]
    else:
        notes.append('مفيش claims.txt — بوابة الادعاءات متخطّاة (متسجلة في CYCLE_LOG)')
    # بوابة اتحطّت جانبًا (مفيش claims.txt) = «عدّى على قد اللي اشتغل»، مش «عدّى».
    # العدد بيتكتب في سطر الحلقة عشان الرقم ما يطمّنش وهو مش مطمّن. (٣٠ ديسمبر)
    env = {'status': 'ok' if all(v is True for v in checks.values()) else 'blocked',
           'checks': checks, 'reasons': reasons, 'notes': notes,
           'artifact': os.path.join(ep, 'lines.txt'), 'confidence': 0.85}
    if 'gate_claims' not in checks:
        mark_skipped(env, 'script/claims: مفيش claims.txt')
    return env


def sec_voice(item, ctx):
    """صوت: السطور اللي مالها ملف بتتولّد، بعدين مانيفست، بعدين بوابة الصوت."""
    ep = item['dir']
    lines = _lines_of(ep)
    if not lines:
        return {'status': 'blocked', 'checks': {'lines_present': False},
                'reasons': ['مفيش سطور يعملها صوت']}
    vod = os.path.join(ep, 'vo')
    os.makedirs(vod, exist_ok=True)
    used, made = [], 0
    for i, line in enumerate(lines, 1):
        wav = os.path.join(vod, 'line_%03d.wav' % i)
        if os.path.isfile(wav) and os.path.getsize(wav) > 2000:
            continue
        if ctx.offline:
            return {'status': 'blocked', 'checks': {'vo_files': False},
                    'reasons': ['offline: مفيش توليد صوت']}
        mp3 = os.path.join(vod, 'line_%03d.mp3' % i)
        out, who, log = providers.run('tts', line, mp3)
        if not out:
            return {'status': 'failed', 'checks': {'tts': False},
                    'reasons': ['كل سلسلة الصوت وقعت: ' + ' · '.join(
                        '%s:%s' % (l['provider'], l.get('error', '')) for l in log)[:250]]}
        used.append('tts:%s' % who)
        try:
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', mp3,
                            '-ar', '44100', '-ac', '1', wav], check=True, timeout=180)
        except Exception as e:  # noqa: BLE001
            return {'status': 'failed', 'checks': {'wav_convert': False},
                    'reasons': ['تحويل mp3→wav فشل: %s' % str(e)[:120]]}
        made += 1
    # المانيفست: بيتبنى لو مش موجود، أو لو اتبنى من مصدر تاني (cards.csv) بدل
    # السكربت. قبل كده كان بيتبنى مرة واحدة بس، فمانيفست قديم من cards.csv كان
    # بيخلّي بوابة الصوت تقول «موثّق» على صوت مش بتاع النص. --force هنا مسموح
    # **بس** لما المصدر مختلف — تغيير ملف صوت نفسه لسه بيفشل عشان يبان.
    man = os.path.join(vod, 'manifest.json')
    vr = subprocess.run([PY, os.path.join(HERE, 'vo_manifest.py'), '--verify', ep],
                        capture_output=True, text=True, timeout=300)
    need_build = (not os.path.isfile(man))
    if not need_build and vr.returncode != 0:
        msg = (vr.stdout or '') + (vr.stderr or '')
        if 'المانيفست اتبنى من' in msg:
            need_build = True
    if need_build:
        r = subprocess.run([PY, os.path.join(HERE, 'vo_manifest.py'), '--build', ep,
                            '--force'], capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            return {'status': 'failed', 'checks': {'vo_manifest_build': False},
                    'reasons': ['بناء المانيفست فشل: %s' % (r.stderr or '')[-200:]]}
        used.append('vo:manifest-rebuilt')
    env = gate_envelope.run_one('vo', ep, ctx.cycle, item['id'], ctx.state_dir,
                                from_stage='voice')
    ok = handoff.may_advance(env)
    return {'status': 'ok' if ok else 'blocked',
            'checks': {'vo_files': True, 'gate_vo': ok},
            'reasons': [] if ok else (env.get('reasons') or ['بوابة الصوت رفضت'])[:4],
            'artifact': vod, 'tools_used': used, 'confidence': 0.9 if ok else 0.4,
            'notes': ['%d سطر · %d صوت جديد' % (len(lines), made)]}


def sec_render(item, ctx):
    """رندر: render30 على الحلقة، بعدين فحص الفيديو. الاتنين لازم يعدّوا."""
    ep = item['dir']
    out = os.path.join(REPO, 'out', item['id'])
    os.makedirs(out, exist_ok=True)
    env_vars = dict(os.environ, GCE_OUT=out)
    if not _rendered(ep):
        if ctx.offline:
            return {'status': 'blocked', 'checks': {'render': False},
                    'reasons': ['offline: مفيش رندر']}
        r = subprocess.run([PY, os.path.join(HERE, 'render30.py'), ep],
                           capture_output=True, text=True, timeout=3300, env=env_vars)
        # render30 بيكتب رسالة الرفض على stdout (GATE: ...) مش على stderr — فالسبب
        # كان بيضيع ويفضل «خرج بـ4:» وبس. بنسجّل الاتنين في ملف بيتحط في التقارير،
        # وبناخد آخر GATE في السبب نفسه.
        log_path = os.path.join(out, 'render30.log')
        try:
            with open(log_path, 'w', encoding='utf-8') as fh:
                fh.write('== stdout ==\n' + (r.stdout or '') +
                         '\n== stderr ==\n' + (r.stderr or ''))
        except OSError as e:  # noqa: BLE001
            log_path = 'مش مكتوب: %s' % str(e)[:60]
        if r.returncode != 0:
            lines = (r.stdout or '').strip().splitlines()
            gates = [l for l in lines if l.lstrip().startswith('GATE:')]
            why = gates[-1] if gates else (lines[-1] if lines else '')
            tail = (why or '') + ' | stderr: ' + ((r.stderr or '').strip()[-160:] or 'فاضي')
            return {'status': 'failed', 'checks': {'render_exit_zero': False},
                    'reasons': ['الرندر خرج بـ%d: %s' % (r.returncode, tail[:400])],
                    'notes': ['لوج الرندر: %s' % log_path]}
    qc = subprocess.run([PY, os.path.join(HERE, 'video_qc.py'), '--dir', out,
                         '--workers', '2', '--expect-size', '1920x1080',
                         '--out', os.path.join(out, 'qc.json')],
                        capture_output=True, text=True, timeout=900)
    ok = qc.returncode == 0
    return {'status': 'ok' if ok else 'blocked',
            'checks': {'render_exit_zero': True, 'video_qc': ok},
            'reasons': [] if ok else ['فحص الفيديو رفض: %s' % (qc.stdout or qc.stderr or '')[-200:]],
            'artifact': out, 'confidence': 0.9 if ok else 0.4,
            'notes': ['الرندر في %s' % out]}


def sec_publish(item, ctx):
    """نشر: حزمة النشر + بوابة الجدولة. الرفع نفسه لو مفاتيحه موجودة."""
    ep = item['dir']
    checks, reasons, notes, used = {}, [], [], []
    # key_scope: مفتاح البوابة غير مفتاح القسم — القسم بيلفّ Stage باسم publish،
    # فمن غير الفصل البوابة بتقرا صف القسم نفسه وتقفل على نفسها.
    env = gate_envelope.run_one('publish', ep, ctx.cycle, item['id'], ctx.state_dir,
                                from_stage='render', key_scope='gate')
    checks['gate_publish'] = handoff.may_advance(env)
    if not checks['gate_publish']:
        reasons += (env.get('reasons') or ['بوابة النشر رفضت'])[:3]
    sched = gate_envelope.run_one('sched', ep, ctx.cycle, item['id'], ctx.state_dir,
                                  from_stage='publish')
    checks['gate_sched'] = handoff.may_advance(sched)
    if not checks['gate_sched']:
        notes.append('جدولة: ' + ' · '.join((sched.get('reasons') or [])[:2]))
    out = {'status': 'ok' if all(v is True for v in checks.values()) else 'blocked',
           'checks': checks, 'reasons': reasons, 'notes': notes, 'tools_used': used,
           'artifact': os.path.join(ep, 'publish_pack.json'), 'confidence': 0.85}
    if _probe_yt()[0] == 'متسجل':
        used.append('youtube:creds')
    else:
        notes.append('الرفع مش موصول (مفيش مفاتيح يوتيوب) — الحزمة جاهزة والرفع يدوي/بعد التوكن')
        mark_skipped(out, 'publish/upload: مفيش مفاتيح يوتيوب')
    return out


def sec_analytics(item, ctx):
    """تحليلات: من الوركبوك والريبو. المشاهدات محتاجة توكن يوتيوب — بتتكتب «مش معروفة»."""
    rows = ctx.wb.read_rows('PIPELINE')
    kpi = ctx.wb.read_rows('KPI_DAILY')
    checks = {'workbook_read': bool(rows or kpi) or not ctx.wb.live}
    notes = ['PIPELINE: %d صف · KPI_DAILY: %d صف' % (len(rows), len(kpi))]
    out = {'status': 'ok' if all(v is True for v in checks.values()) else 'blocked',
           'checks': checks,
           'reasons': [] if checks['workbook_read'] else ['الوركبوك مش مقروء: %s' % ctx.wb.note],
           'notes': notes, 'confidence': 0.8}
    if not _probe_yt()[0] == 'متسجل':
        notes.append('المشاهدات مش معروفة: مفيش توكن YouTube Analytics — الرقم مش بيتخمّن')
        mark_skipped(out, 'analytics/views: مفيش توكن يوتيوب')
    return out


SECTION_FN = {'research': sec_research, 'script': sec_script, 'voice': sec_voice,
              'render': sec_render, 'publish': sec_publish, 'analytics': sec_analytics}


# ---------------------------------------------------------------- الدورة

class Ctx(object):
    def __init__(self, cycle, state_dir, wb, offline=False, inject='', inject_count=1):
        self.inject_count = inject_count
        self.cycle = cycle
        self.state_dir = state_dir
        self.wb = wb
        self.offline = offline
        self.inject = inject
        self.notes = []
        self.used = set()


def run_item(item, ctx, start):
    """الأقسام بالترتيب من `start` لحد أول رفض. كل قسم جوه Stage بتاعته.

    `--inject-count N` بيكرّر الفشل المتعمد N مرة (كل مرة بمفتاح تكرار مختلف عشان
    القاطع يعدّهم فشل متتالي مش إعادة تشغيل)، وبعدهم محاولة حقيقية واحدة — اللي
    المفروض تلاقي القاطع مفتوح وترجّع `blocked_until`.
    """
    if ctx.inject and ctx.inject_count > 1:
        sec = ctx.inject
        out = []
        def boom():
            return {'status': 'failed', 'checks': {'injected_failure': False},
                    'reasons': ['فشل متعمد (%s) — إثبات إن القاطع بيمسك' % sec]}
        for i in range(ctx.inject_count):
            out.append(handoff.Stage(sec, ctx.state_dir).run(
                cycle_id='%s-f%d' % (ctx.cycle, i), item_id=item['id'], fn=boom,
                from_stage='score', to_stage=sec))
        # بعد N فشل: محاولة حقيقية على نفس القسم — القاطع المفروض يكون open
        out.append(handoff.Stage(sec, ctx.state_dir).run(
            cycle_id='%s-probe' % ctx.cycle, item_id=item['id'],
            fn=lambda: SECTION_FN[sec](item, ctx), from_stage='score', to_stage=sec))
        return out
    chain = SECTIONS[SECTIONS.index(start):]
    out = []
    prev = 'score'
    for sec in chain:
        fn = SECTION_FN[sec]
        if ctx.inject == sec:
            def boom():
                return {'status': 'failed', 'checks': {'injected_failure': False},
                        'reasons': ['فشل متعمد (%s) — إثبات إن القاطع بيمسك' % sec]}
            env = handoff.Stage(sec, ctx.state_dir).run(
                cycle_id=ctx.cycle, item_id=item['id'], fn=boom,
                from_stage=prev, to_stage=sec)
        else:
            def wrapped(fn=fn, sec=sec):
                out = fn(item, ctx)
                out = ensure_evidence(out)
                if isinstance(out, dict):
                    for n in (out.get('notes') or []):
                        ctx.notes.append('%s/%s: %s' % (item['id'], sec, n))
                    for t in (out.get('tools_used') or []):
                        ctx.used.add(t)
                return out
            env = handoff.Stage(sec, ctx.state_dir).run(
                cycle_id=ctx.cycle, item_id=item['id'], fn=wrapped,
                from_stage=prev, to_stage=sec)
        out.append(env)
        if not handoff.may_advance(env):
            break
        prev = sec
    return out


def ensure_evidence(out):
    """قسم بيرجع «تمام» من غير فحص ولا تخطّي معدود = تشغيل أخضر ماعملش حاجة.

    main، ٣٠ ديسمبر: الحكم في مكان واحد، مش في كل قسم — والقسم اللي بيتخطّى لازم
    يعدّ تخطّيه (`mark_skipped`)، وإلا النتيجة «مفيش دليل» مش «تمام».
    """
    if (isinstance(out, dict) and out.get('status') == 'ok'
            and not out.get('checks') and not out.get('skipped')):
        return dict(out, status='blocked', checks={'anything_checked': False},
                    reasons=['القسم رجع تمام من غير أي فحص ولا تخطّي معدود '
                             '— مفيش دليل إنه عمل حاجة'])
    return out


def mark_skipped(env, why):
    """عدّاد تخطّي لكل قسم: العدد + السبب.

    main، ٣٠ ديسمبر: `claims` كان القسم الوحيد اللي بيعدّ تخطّيه. باقي الأقسام
    كانت بتتخطّى وتسيب ملاحظة في الـnotes بس — وسطر الحلقة يقول «تمام». القسم
    اللي بيتخطّى ومابيعدّش تخطّيه = تشغيل أخضر ماعملش حاجة.
    """
    env['skipped'] = int(env.get('skipped') or 0) + 1
    env.setdefault('skipped_why', []).append(why)
    return env


def _cycle_log_row(ctx, envs, items, doctor_rows, start_ts):
    used, skipped = [], []
    for r in doctor_rows:
        if r['state'] in ('شغال', 'متسجل'):
            used.append(r['tool'])
        else:
            skipped.append('%s: %s (%s)' % (r['tool'], r['state'], r['detail']))
    used = sorted(set(used) | ctx.used)
    # عدّاد التخطّي لكل قسم — الرقم في سطر الحلقة، مش في الـnotes اللي محدش بيقراها.
    per_sec = {}
    for e in envs:
        if e.get('skipped'):
            per_sec[e.get('to')] = per_sec.get(e.get('to'), 0) + int(e['skipped'])
    skip_line = ' · '.join('%s %d' % (sec, per_sec[sec]) for sec in SECTIONS if sec in per_sec)
    stale = ['%s/%s (من %s)' % (e.get('item_id'), e.get('to'), e.get('stale_inflight'))
             for e in envs if e.get('stale_inflight')]
    acts, blockers, rejected = [], [], 0
    for e in envs:
        tag = '%s/%s:%s' % (e.get('item_id'), e.get('to'), e.get('status'))
        if e.get('skipped'):
            tag += ' (متخطّى %d)' % int(e['skipped'])
        if handoff.may_advance(e):
            acts.append(tag)
        else:
            rejected += 1
            blockers.append('%s — %s' % (tag, ' · '.join((e.get('reasons') or [])[:2])))
    for it in items:
        acts.append('score:%s→%s' % (it['id'], it.get('next')))
    return [ctx.cycle, handoff.iso(now_utc()), 'cron',
            ' · '.join(acts)[:1800] or 'مفيش عناصر',
            ' · '.join(sorted(set(used)))[:900],
            ((' · '.join(skipped) + (' · متخطّى لكل قسم: ' + skip_line if skip_line else ''))
             if (skipped or skip_line) else '')[:1800],
            (' · '.join(['لقيت %d inflight قديم — علّمته stale وأعدت التنفيذ: %s'
                         % (len(stale), ' · '.join(stale))] if stale else [] +
                        sorted({n for e in envs for n in (e.get('notes') or [])}))
             or ' · '.join(ctx.notes))[:900],
            '', ' · '.join(blockers)[:1200] or 'مفيش',
            'الدورة الجاية تكمل من أول قسم رفض لكل عنصر',
            'CYCLE_LOG · ERROR_LOG · KPI_DAILY · SYSTEM_HEALTH',
            '%d عنصر · %d قسم' % (len(items), len(envs)), ','.join(SECTIONS), rejected]


def cycle(args):
    state_dir = os.environ.get('GCE_STATE_DIR', os.path.join(REPO, 'state'))
    os.makedirs(state_dir, exist_ok=True)
    cycle_id = args.cycle or 'cyc-%s-%s' % (now_utc().strftime('%Y%m%dT%H%M%SZ'),
                                            os.environ.get('GITHUB_RUN_ID', 'local'))
    wb = Workbook(state_dir)
    ctx = Ctx(cycle_id, state_dir, wb, offline=args.offline, inject=args.inject,
              inject_count=args.inject_count)
    # بدون كسور الثانية: سطور السجل بتتكتب بثانية صحيحة، والمقارنة كانت بتسقط السطر
    started = now_utc().replace(microsecond=0)

    items = discover(REPO, wb, ctx)
    for it in items:
        it['next'] = next_section(it)
    items = [it for it in items if it['next'] in SECTIONS]
    items.sort(key=lambda i: SECTIONS.index(i['next']))
    picked = items[:max(1, args.limit)]

    envs = []
    for it in picked:
        envs += run_item(it, ctx, it['next'])

    doc = doctor(ctx)
    # ١) سجل الدورة
    wb.append('CYCLE_LOG', [_cycle_log_row(ctx, envs, picked, doc, started)])
    # ٢) سجل الأخطاء — من ملف القاطع، السطور اللي اتكتبت في الدورة دي
    errs = handoff.ErrorLog(state_dir).rows()
    fresh = [r for r in errs if (handoff.parse_ts(r.get('ts')) or started) >= started]
    if fresh:
        wb.append('ERROR_LOG', [[r.get('ts'), r.get('cycle_id'), r.get('stage'),
                                 ' · '.join((r.get('reasons') or [])[:3]),
                                 'مسجّل في DEAD_LETTER', 'الدورة الجاية', 'high' if
                                 r.get('reason_code') == 'circuit_open' else 'med',
                                 'نعم' if r.get('reason_code') == 'circuit_open' else 'لا',
                                 '', '', r.get('reason_code'), '', '',
                                 ''] for r in fresh])
    # ٣) صحة النظام: قسم لكل مرحلة + أداة لكل سطر في السجل
    health = []
    for sec in SECTIONS:
        st = handoff.Stage(sec, state_dir)
        snap = st.snapshot()
        br = snap['breaker']
        ok = [e for e in envs if e.get('to') == sec and handoff.may_advance(e)]
        bad = [e for e in envs if e.get('to') == sec and not handoff.may_advance(e)]
        tot = len(ok) + len(bad)
        health.append([sec, sec, '≥97%', '%d/%d' % (len(ok), tot),
                       round(100.0 * len(ok) / tot, 1) if tot else '', '', '',
                       br['state'], handoff.iso(now_utc()), handoff.iso(now_utc())])
    wb.append('SYSTEM_HEALTH', health)
    # ٣-ب) سجل الأدوات: **إضافة بس** في TOOL_REGISTRY_RAW. تاب TOOL_REGISTRY العريض
    #     بقى عرض بصيغة (آخر صف لكل tool_name)، فمفيش update خالص — وده بيشيل
    #     تعارض `doPost` (المفتاح المشترك ومفتاح الصف كانوا في نفس الحقل) من الطريق.
    #     أي حد بيكتب صف بإيده في العريض لازم يحطه في RAW كمان، وإلا العرض بيغطيه.
    STATE_EN = {'شغال': 'active', 'متسجل': 'active', 'مش موصول': 'not_connected',
                'واقع': 'down', 'ميت': 'dead', 'مدفوع': 'paid_excluded',
                'محدود': 'limited', 'بينتهي': 'expiring', 'مش متفحص': 'untested'}
    now_iso = handoff.iso(now_utc())
    # ملاحظات اللي كتبوا بإيدهم في العريض بتتنقل مع صف المايسترو، وإلا العرض (اللي
    # بياخد الأحدث) يغطيها ويضيع كلام مكتوب.
    manual = {}
    for row in wb.read_rows('TOOL_REGISTRY_RAW'):
        if (isinstance(row, list) and len(row) >= 12
                and str(row[11]).strip() == 'manual' and str(row[0]).strip()):
            note = str(row[10]).strip() if len(row) > 10 else ''
            if note:
                manual[str(row[0]).strip().split(' (')[0].lower()] = note
    raw_rows = []
    for r in doc:
        key = r['tool'].split(' (')[0].strip().lower()
        note = manual.get(key) or 'كتبه المايسترو تلقائيًا'
        raw_rows.append([r['tool'], r['section'], '', '', '', now_iso, '',
                         STATE_EN.get(r['state'], r['state']), r['detail'][:200],
                         '', note[:200], 'maestro'])
    wb.append('TOOL_REGISTRY_RAW', raw_rows)
    # ٤) KPI اليوم — عمودين منفصلين، كل واحد بيقول مصدره في الهيدر:
    #    scheduled_from_pipeline = كل صف تاريخه النهارده (أي حالة)
    #    published_from_pipeline = بس اللي حالته published
    #    وأعمدة analytics_* مصدرها الأناليتكس، المايسترو مابيكتبهاش.
    today = cairo_day()
    scheduled, published = kpi_counts(wb.read_rows('PIPELINE'), today)
    # إضافة بس في KPI_DAILY_RAW: التاريخ + ١٣ عمود أناليتكس فاضية + العمودين.
    wb.append('KPI_DAILY_RAW', [[today] + [''] * 13 + [scheduled, published]])
    # ٥) حالة العناصر في PIPELINE (لو العنصر أصله من الشيت)
    for it in picked:
        env = [e for e in envs if e.get('item_id') == it['id']]
        if not env:
            continue
        last = env[-1]
        pack = os.path.join(it['dir'] or '', 'publish_pack.json')
        if (last.get('to') == 'publish' and not handoff.may_advance(last)
                and it['dir'] and os.path.isfile(pack)):
            # الحزمة جاهزة والرفع مش شغلنا — الحالة النهائية «مستنية الناشر»،
            # مش محاولة فاشلة. (٣٠ ديسمبر)
            status = 'ready-for-publish'
        else:
            status = ('published' if it['next'] == 'analytics' and handoff.may_advance(last)
                      else ('blocked' if not handoff.may_advance(last) else last.get('to')))
        # حالة العنصر: append فقط في PIPELINE_LOG — مفيش update على أي تاب.
        try:
            wb.append('PIPELINE_LOG', [[it['id'], status, handoff.iso(now_utc())]])
        except Exception as e:
            print('PIPELINE_LOG append failed:', e)

    summary = {
        'cycle_id': cycle_id,
        'items': [{'id': i['id'], 'started_at': i['next']} for i in picked],
        'envelopes': [{k: e.get(k) for k in ('item_id', 'to', 'status', 'reasons',
                                             'replayed', 'executed', 'blocked_until')}
                      for e in envs],
        'breakers': {e.get('to'): (e.get('breaker') or {}).get('state') for e in envs},
        'breaker_detail': {e.get('to'): (e.get('breaker') or {}) for e in envs},
        'parked': len(fresh),
        'workbook': {'live': wb.live, 'note': wb.note},
        'tools': doc,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as fh:
            fh.write('### دورة %s\n\n' % cycle_id)
            fh.write('| عنصر | قسم | حالة |\n|---|---|---|\n')
            for e in envs:
                fh.write('| %s | %s | %s |\n' % (e.get('item_id'), e.get('to'), e.get('status')))
            fh.write('\n**الوركبوك:** %s\n' % ('موصول' if wb.live else wb.note))
    return 3 if (args.strict and fresh) else 0


def main():
    ap = argparse.ArgumentParser(description='المايسترو: دورة واحدة على الخط')
    sub = ap.add_subparsers(dest='cmd')
    c = sub.add_parser('cycle')
    c.add_argument('--limit', type=int, default=3)
    c.add_argument('--cycle', default='')
    c.add_argument('--inject-failure', default='', dest='inject')
    c.add_argument('--inject-count', type=int, default=1, dest='inject_count')
    c.add_argument('--offline', action='store_true')
    c.add_argument('--strict', action='store_true')
    c.add_argument('--reset-breakers', action='store_true', dest='reset_breakers',
                   help='صفّر حالة القواطع (بعد إصلاح السبب الجذري) قبل الدورة')
    d = sub.add_parser('doctor')
    d.add_argument('--offline', action='store_true')
    s = sub.add_parser('score')
    s.add_argument('--offline', action='store_true')
    a = ap.parse_args()

    if getattr(a, 'reset_breakers', False):
        d = os.path.join(os.environ.get('GCE_STATE_DIR',
                                        os.path.join(REPO, 'state')), 'breakers')
        n = 0
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.endswith('.json'):
                    os.remove(os.path.join(d, f))
                    n += 1
        print('اتصفّر %d قاطع في %s' % (n, d))

    if a.cmd == 'doctor':
        ctx = Ctx('doctor', os.environ.get('GCE_STATE_DIR', os.path.join(REPO, 'state')),
                  Workbook(os.environ.get('GCE_STATE_DIR', os.path.join(REPO, 'state'))),
                  offline=a.offline)
        rows = doctor(ctx)
        w = max(len(r['tool']) for r in rows)
        print('%-*s  %-22s %-10s %s' % (w, 'الأداة', 'القسم', 'الحالة', 'السبب/التفصيل'))
        for r in rows:
            print('%-*s  %-22s %-10s %s' % (w, r['tool'], r['section'], r['state'],
                                            r['detail'][:110]))
        up = len([r for r in rows if r['state'] in ('شغال', 'متسجل')])
        untested = len([r for r in rows if not r['probed']])
        print('\n%d من %d أداة موصولة · %d مش متفحصة · الباقي مكتوب سببه'
              % (up, len(rows), untested))
        return 0
    if a.cmd == 'score':
        st = os.environ.get('GCE_STATE_DIR', os.path.join(REPO, 'state'))
        wb = Workbook(st)
        ctx = Ctx('score', st, wb, offline=a.offline)
        items = discover(REPO, wb, ctx)
        for it in items:
            print('%-14s %-10s %-8s %s' % (it['id'], it['from'], next_section(it),
                                           it['dir'] or '(مفيش مجلد)'))
        print('%d عنصر' % len(items))
        return 0
    if a.cmd == 'cycle':
        return cycle(a)
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
