#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reach — مصفوفة الوصول: كل مصدر بيوصل من مين، بسرعة قد إيه.

ليه: رنرز GitHub مش شايفين نفس الإنترنت اللي صندوق الإنتاج شايفه. مصدر واحد
(publicarchive) عمل timeout من الـrunner وهو شغال من الصندوق — يعني خطة «انقل
الشغل على الرنرز» ممكن تكسر قسم كامل من غير ما حد ياخد باله.

القاعدة: **الوصول بيتقاس مش بيتخمّن.** كل جهة (الرنر / الصندوق) بتقيس بنفسها
وبتكتب عمودها هي بس. `reachable_prod` مش بيتكتب من الرنر أبدًا.

    python3 tools/reach.py --side runner        # على GitHub Actions
    python3 tools/reach.py --side prod          # على صندوق الإنتاج
    python3 tools/reach.py --side runner --dry  # من غير كتابة

الوصول = وصلنا رد HTTP (أي كود، حتى 401/403/404 — يعني الشبكة والـDNS شغالين).
timeout أو فشل DNS = مش موصول. الفرق مهم: 403 معناه السيرفر بيرد ويرفض، مش مقطوع.
"""
import argparse
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
REPO = os.path.dirname(HERE)
import handoff          # noqa: E402
import maestro          # noqa: E402

UA = maestro.UA
TIMEOUT = 15
SHEET = 'SOURCE_REACH'


def endpoints():
    """المصادر اللي بنحتاجها فعلاً — الراوتر الأول لأنه بوّابة كل حاجة تانية."""
    router = (os.environ.get('GCE_ROUTER_URL') or '').strip() or 'https://quota-router.g2512benz.workers.dev'
    out = [('router (quota-router /health)', router.rstrip('/') + '/health')]
    for name, url in [
        ('gemini (generativelanguage)', 'https://generativelanguage.googleapis.com/v1beta/models'),
        ('groq', 'https://api.groq.com/openai/v1/models'),
        ('cloudflare api', 'https://api.cloudflare.com/client/v4/accounts'),
        ('huggingface', 'https://huggingface.co/api/models?limit=1'),
        ('kaggle', 'https://www.kaggle.com/api/v1/datasets/list'),
        ('lightning ai', 'https://lightning.ai'),
        ('youtube data api', 'https://www.googleapis.com/youtube/v3/videos'),
        ('github api', 'https://api.github.com'),
        ('sheet bridge (apps script)', (os.environ.get('GCE_SHEET_WEBAPP') or 'https://script.google.com').strip()),
    ]:
        out.append((name, url))
    return out


def episode_sources():
    """كل رابط في sources.csv لأي حلقة في queue/ — المصادر الحقيقية اللي بنشتغل عليها."""
    q = os.path.join(REPO, 'queue')
    out = []
    if not os.path.isdir(q):
        return out
    for ep in sorted(os.listdir(q)):
        p = os.path.join(q, ep, 'sources.csv')
        if not os.path.isfile(p):
            continue
        rows = maestro._read_csv(p)
        for r in rows:
            u = (r.get('url') or '').strip()
            if u.startswith('http'):
                out.append(('%s: سطر %s' % (ep, r.get('line') or '?'), u))
    return out


def probe(url):
    """(وصلنا؟، كود HTTP، مللي ثانية، تفصيل).

    بيجرّب UA المتصفح الأول، ولو 403 يجرّب UA زي curl — مواقع كتير بتحظر
    المتصفح وبتسمح لـcurl، والـ403 ساعتها مش «مش موصول».
    """
    t0 = time.time()
    last = None
    for ua in getattr(maestro, 'UA_FALLBACKS', (UA,)):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': ua})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return True, r.status, int((time.time() - t0) * 1000), ''
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 403:
                continue
            return True, e.code, int((time.time() - t0) * 1000), 'HTTP %s' % e.code
        except (urllib.error.URLError, socket.timeout, OSError) as e:
            reason = getattr(e, 'reason', e)
            return False, 0, int((time.time() - t0) * 1000), str(reason)[:120]
    if last is not None:
        return True, last.code, int((time.time() - t0) * 1000), 'HTTP %s (بعد تجربة UA)' % last.code
    return False, 0, int((time.time() - t0) * 1000), 'فشل' 


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--side', required=True, choices=['runner', 'prod'])
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--state-dir', default=os.environ.get('GCE_STATE_DIR', os.path.join(REPO, 'state')))
    a = ap.parse_args()

    targets = endpoints() + episode_sources()
    rows = []
    for name, url in targets:
        ok, code, ms, detail = probe(url)
        rows.append({'source': name, 'url': url, 'reachable': ok, 'http_status': code,
                     'latency_ms': ms, 'detail': detail})
        print('%-34s %-6s %-4s %6dms  %s' % (name[:34], 'موصول' if ok else 'مقطوع',
                                             code or '-', ms, detail))

    if a.dry:
        return 0
    wb = maestro.Workbook(a.state_dir)
    if not wb.live:
        print('الوركبوك مش موصول (%s) — القياس اتطبع بس' % wb.note)
        return 0

    # الكتابة **إضافة بس** في تاب طويل (source · side · ...). السبب مش تفضيل:
    # جسر الوركبوك عنده تعارض أسماء — `key` هو المفتاح المشترك ومفتاح الصف في نفس
    # الوقت، فعمليات update/upsert بترجع `bad auth`. الإضافة والقراية شغالين،
    # فالجهتين بيضيفوا صفوفهم، والدمج بيحصل وقت القراءة على آخر صف لكل جهة.
    now = handoff.iso(maestro.now_utc())
    rows_out = [[r['source'], a.side, 'yes' if r['reachable'] else 'no',
                 str(r['http_status'] or ''), str(r['latency_ms']), now,
                 r['url'], r['detail'][:120]] for r in rows]
    written = wb.append('SOURCE_REACH_RAW', rows_out)
    print('%s: %d مصدر اتقاس واتكتب في %s' % (a.side, written, SHEET))
    if wb.note:
        print('ملاحظة الوركبوك:', wb.note)
    return 0


if __name__ == '__main__':
    sys.exit(main())
