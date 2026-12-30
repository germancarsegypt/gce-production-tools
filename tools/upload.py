"""رفع فيديو على يوتيوب بالـAPI — البديل لمسار المتصفح.

ليه: الرفع كان الخطوة الوحيدة على مورد واحد (متصفح على حساب القناة). لو المتصفح
وقع أو الحساب اتحظر، مفيش نشر. ده مسار تاني مستقل تماماً.

الإعداد (مرة واحدة، بره الريبو):
    ~/.gce/yt_creds.json   {"client_id": "...", "client_secret": "...",
                            "refresh_token": "..."}      (mode 600)
أو متغيرات البيئة GCE_YT_CLIENT_ID / GCE_YT_CLIENT_SECRET / GCE_YT_REFRESH_TOKEN.

**مفيش أي مفتاح في الريبو.** الأداة بتقرا من بره الريبو بس، وبترفض تشتغل لو
المفاتيح مكتوبة في ملف جوه الريبو.

الاستخدام:
    python3 tools/upload.py --file out/ep97_final.mp4 --title "..." --privacy private
    python3 tools/upload.py --file ... --title ... --publish-at 2026-12-28T21:00:00Z
    python3 tools/upload.py --check        # التوكن شغال ولا لأ، من غير رفع

الصلاحية المطلوبة: youtube.upload بس (مش إدارة القناة كلها).
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TOKEN_URL = 'https://oauth2.googleapis.com/token'
UPLOAD_URL = ('https://www.googleapis.com/upload/youtube/v3/videos'
              '?uploadType=resumable&part=snippet,status')
CREDS_DEFAULT = os.path.expanduser('~/.gce/yt_creds.json')
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def creds(path=None):
    """المفاتيح من بره الريبو. لو لقيتها جوه الريبو، بنرفض."""
    cid = os.environ.get('GCE_YT_CLIENT_ID')
    sec = os.environ.get('GCE_YT_CLIENT_SECRET')
    ref = os.environ.get('GCE_YT_REFRESH_TOKEN')
    if cid and sec and ref:
        return {'client_id': cid, 'client_secret': sec, 'refresh_token': ref}
    p = os.path.abspath(path or CREDS_DEFAULT)
    if p.startswith(REPO + os.sep):
        print('المفاتيح جوه الريبو (%s) — ممنوع. حطها بره.' % p, file=sys.stderr); raise SystemExit(2)
    if not os.path.exists(p):
        print('مفيش ملف مفاتيح: %s' % p, file=sys.stderr); raise SystemExit(2)
    with open(p, encoding='utf-8') as f:
        d = json.load(f)
    for k in ('client_id', 'client_secret', 'refresh_token'):
        if not d.get(k):
            print('ناقص %s في %s' % (k, p), file=sys.stderr); raise SystemExit(2)
    return d


def access_token(c):
    body = urllib.parse.urlencode({
        'client_id': c['client_id'], 'client_secret': c['client_secret'],
        'refresh_token': c['refresh_token'], 'grant_type': 'refresh_token',
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body,
                                 headers={'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())['access_token']


def upload(path, title, description='', privacy='private', publish_at=None,
           tags=None, category='2', made_for_kids=False, creds_path=None):
    """رفع بجلسة resumable. بيرجّع dict فيه id والرابط، أو error."""
    c = creds(creds_path)
    tok = access_token(c)
    size = os.path.getsize(path)
    meta = {'snippet': {'title': title[:100], 'description': description[:5000],
                        'categoryId': category},
            # إعلان المحتوى المولّد بالذكاء الاصطناعي جزء من الـpayload مش خيار:
            # القناة كلها محتوى مولّد، والمسار التاني (upload_gate) بيحطه صراحةً.
            'status': {'privacyStatus': privacy, 'selfDeclaredMadeForKids': made_for_kids,
                       'containsSyntheticMedia': True}}
    if tags:
        meta['snippet']['tags'] = tags[:30]
    if publish_at:
        # الجدولة بتحتاج privacyStatus=private + publishAt
        meta['status']['privacyStatus'] = 'private'
        meta['status']['publishAt'] = publish_at

    req = urllib.request.Request(
        UPLOAD_URL, data=json.dumps(meta).encode(),
        headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json',
                 'X-Upload-Content-Length': str(size),
                 'X-Upload-Content-Type': 'video/*'})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            session = r.headers.get('Location')
    except urllib.error.HTTPError as e:
        return {'ok': False, 'error': 'بدء الرفع فشل: %s' % e.read()[:300].decode('utf8', 'replace')}

    with open(path, 'rb') as f:
        data = f.read()
    put = urllib.request.Request(
        session, data=data, method='PUT',
        headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'video/*',
                 'Content-Length': str(size)})
    try:
        with urllib.request.urlopen(put, timeout=3600) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {'ok': False, 'error': 'الرفع فشل: %s' % e.read()[:300].decode('utf8', 'replace')}
    return {'ok': True, 'id': d.get('id'), 'privacy': d.get('status', {}).get('privacyStatus'),
            'publish_at': d.get('status', {}).get('publishAt'),
            'url': 'https://youtu.be/%s' % d.get('id'),
            'studio': 'https://studio.youtube.com/video/%s/edit' % d.get('id'),
            'seconds': round(time.time() - t0, 1), 'bytes': size}


def check(creds_path=None):
    """التوكن بيطلع ولا لأ. الصلاحية رفع بس، فمفيش قراءة نختبرها — النداء على
    videos.list بيرجع 403 insufficient scope وده مش عيب في الإعداد."""
    c = creds(creds_path)
    try:
        tok = access_token(c)
    except urllib.error.HTTPError as e:
        return {'ok': False, 'token': 'فشل', 'error': e.read()[:200].decode('utf8', 'replace')}
    return {'ok': bool(tok), 'token': 'شغال' if tok else 'فاضي',
            'scope': 'youtube.upload',
            'client_id': c['client_id'][:24] + '…'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default=None)
    ap.add_argument('--title', default=None)
    ap.add_argument('--description', default='')
    ap.add_argument('--privacy', default='private', choices=['private', 'unlisted', 'public'])
    ap.add_argument('--publish-at', dest='publish_at', default=None,
                    help='ISO 8601 UTC، مثال 2026-12-28T21:00:00Z (بيخلّي الحالة private). '
                         'مطلوب: من غيره gate1 (٣٤ فحص) مايقدرش يشتغل')
    ap.add_argument('--tags', default='')
    ap.add_argument('--creds', default=None, help='مسار ملف المفاتيح (افتراضي ~/.gce/yt_creds.json)')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()

    if a.check:
        r = check(a.creds)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get('ok') else 1
    if not a.file or not a.title:
        print('محتاج --file و--title')
        return 2
    if not os.path.exists(a.file):
        print('مفيش ملف:', a.file)
        return 2

    # البوابة قبل أي حاجة: قبل ما نشوف المفاتيح وقبل ما يتبعت بايت. المسار ده كان
    # بيوصل للـAPI من غير أي شرط من شروط النشر (main، 30 ديسمبر).
    gate = os.path.join(REPO, 'gates', 'prepublish_gate.py')
    if not os.path.isfile(gate):
        print('REFUSED: بوابة النشر مش موجودة (%s) — مفيش رفع من غيرها' % gate)
        return 3
    cmd = [sys.executable, gate, '--file', a.file, '--title', a.title,
           '--desc', a.description or '']
    if a.publish_at:
        cmd += ['--publish-at', a.publish_at]
    g = subprocess.run(cmd, capture_output=True, text=True)
    print((g.stdout or '').strip() or (g.stderr or '').strip())
    if g.returncode != 0:
        print('REFUSED: الرفع متوقف — شرط من شروط النشر مااتحققش (كود %d)' % g.returncode)
        return 3

    r = upload(a.file, a.title, a.description, a.privacy, a.publish_at,
               [t for t in a.tags.split(',') if t.strip()], creds_path=a.creds)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if not r.get('ok'):
        return 1

    # السجل: بعد رفع ناجح بس. من غير الكتابة دي الحارس الليلي بيفضل يقول
    # «الجدول فاضي» — والرفع نفسه صح.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import slot_record as SR
    except Exception as e:  # noqa: BLE001
        print('REFUSED: الفيديو اترفع والجدول ماتسجلش — slot_record مش مقروء: %s' % e)
        return 3
    slots = (os.environ.get('GCE_SLOTS')
             or os.path.join(REPO, 'schedule', 'slots.json'))
    try:
        ok, msg, _day = SR.record(slots, *SR.cairo_slot(a.publish_at), platform='youtube')
        print('OK ' + msg)
    except Exception as e:  # noqa: BLE001
        print('REFUSED: الفيديو اترفع (%s) والجدول ماتسجلش — %s' % (r.get('id'), e))
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
