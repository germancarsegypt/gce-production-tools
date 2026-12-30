#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تدقيق جدولة يوتيوب: الوركبوك بيقول إيه، ويوتيوب بيقول إيه.

بيقرا صفوف PIPELINE اللي تاريخها بعد النهارده، بيسأل YouTube Data API
(`videos.list?part=status,snippet`) عن publishAt وprivacyStatus، وبيكتب
النتيجة في تاب SCHEDULE_AUDIT — من غير ما يعدّل أي صف في PIPELINE.
"""
import argparse
import datetime
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maestro  # noqa: E402
import upload   # noqa: E402

API = 'https://www.googleapis.com/youtube/v3/videos'


def future_rows(wb, today=None):
    """صفوف PIPELINE اللي لسه مجدولة بعد النهارده."""
    today = today or maestro.cairo_day()
    out = []
    for r in wb.read_rows('PIPELINE'):
        if not isinstance(r, list) or len(r) <= 11:
            continue
        d = maestro.day_key(r[11])
        if not d or d <= today:
            continue
        out.append({
            'idea_id': str(r[0]).strip(),
            'workbook_date': d,
            'status': str(r[6]).strip() if len(r) > 6 else '',
            'video_id': str(r[12]).strip() if len(r) > 12 else '',
        })
    return out


def youtube(items, tok, chunk=50):
    """videos.list لكل المعرفات. بيرجّع dict: id -> {publish_at, privacy, uploaded}."""
    out = {}
    ids = [i['video_id'] for i in items if i['video_id']]
    for i in range(0, len(ids), chunk):
        part = ids[i:i + chunk]
        q = urllib.parse.urlencode({'part': 'status,snippet', 'id': ','.join(part)})
        req = urllib.request.Request(API + '?' + q,
                                     headers={'Authorization': 'Bearer ' + tok})
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        for it in data.get('items') or []:
            st = it.get('status') or {}
            sn = it.get('snippet') or {}
            out[it.get('id')] = {
                'publish_at': st.get('publishAt') or '',
                'privacy': st.get('privacyStatus') or '',
                'upload_status': st.get('uploadStatus') or '',
                'published_at': sn.get('publishedAt') or '',
            }
    return out


def verdict(row, yt):
    """حكم واحد لكل صف. القاعدة: يوتيوب هو الحقيقة، الوركبوك مجرد ادّعاء."""
    if not row['video_id']:
        return 'no_video_id'
    if not yt:
        return 'not_found_on_youtube'
    pa = (yt.get('publish_at') or '')[:10]
    pub = (yt.get('published_at') or '')[:10]
    privacy = yt.get('privacy') or ''
    if pa:
        return 'scheduled_ok' if pa[:4] in ('2027', '2028') else 'workbook_wrong'
    if privacy == 'public' or pub:
        return 'already_public'
    if privacy == 'private':
        return 'workbook_wrong'
    return 'unclear'


def run(args):
    wb = maestro.Workbook(args.state_dir)
    rows = future_rows(wb)
    if not rows:
        print('مفيش صفوف مستقبلية — مفيش حاجة نتدققها')
        return 0

    tok = ''
    if not args.dry:
        tok = upload.access_token(upload.creds())
    got = {} if args.dry else youtube(rows, tok)

    checked = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    out = []
    for r in rows:
        yt = got.get(r['video_id']) or {}
        out.append([r['video_id'], r['idea_id'], r['workbook_date'],
                    yt.get('publish_at', ''), yt.get('privacy', ''),
                    'dry' if args.dry else verdict(r, yt), checked])

    summary = {}
    for r in out:
        summary[r[5]] = summary.get(r[5], 0) + 1
    print(json.dumps({'rows': len(out), 'verdicts': summary}, ensure_ascii=False))

    if args.dry:
        return 0

    wb.append('SCHEDULE_AUDIT', out)
    wb.append('CYCLE_LOG', [['audit-%s' % checked.replace(':', '').replace('-', '')[:15],
                             checked, 'schedule_audit',
                             ' · '.join('%s=%d' % (k, v) for k, v in sorted(summary.items())),
                             'youtube.videos.list', '', '', '', '', '', '', '', '', '']])
    return 0


def main():
    ap = argparse.ArgumentParser(description='تدقيق جدولة يوتيوب مقابل الوركبوك')
    ap.add_argument('--state-dir', default='state')
    ap.add_argument('--dry', action='store_true', help='من غير نت: الصفوف بس')
    return run(ap.parse_args())


if __name__ == '__main__':
    sys.exit(main())
