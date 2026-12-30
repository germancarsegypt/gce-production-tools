#!/usr/bin/env python3
"""Upload a video to the GCE channel with hard gates.
Usage: upload_gate.py <file> <title-file> <desc-file> <publish_at ISO>
Refuses to upload if the description lacks the disclosure or non-affiliation line,
or if gate1 does not PASS on the file, or if the title is empty.
"""
import json, sys, os, subprocess, urllib.request, datetime

# مجلد الحالة: البيئة الأول، والافتراضي هو المسار اللي الأداة اشتغلت عليه دايمًا
# (main، 30 ديسمبر). المتغيّر مش متظبط = نفس السلوك بالحرف.
STATE = os.environ.get('GCE_STATE', '/downloads/gce_state')

LOG=os.path.join(STATE, 'upload_log.tsv')
def tok(): return json.load(open(os.path.join(STATE, 'access.json')))['access_token']

def die(msg):
    print('REFUSED:', msg); sys.exit(3)

argv=[a for a in sys.argv[1:]]
ssim=None; waiver=None
for a in list(argv):
    if a.startswith('--ssim='):
        ssim=a.split('=',1)[1]; argv.remove(a)
    elif a.startswith('--ssim-waiver='):
        waiver=a.split('=',1)[1]; argv.remove(a)
if len(argv)<4: die('usage: upload_gate.py <file> <title> <desc> <publish_at> [--ssim=0.99]')
path, title_file, desc_file, publish_at = argv[:4]
title = open(title_file, encoding='utf-8').read().strip()
desc  = open(desc_file, encoding='utf-8').read()
if not title: die('title is empty')
# الشروط كلها في مكان واحد: `prepublish_gate.py`. الباب التاني للرفع
# (`tools/upload.py`) بينادي نفس الملف، فمفيش نسختين من نفس القرار (main، 30 ديسمبر).
_pg_args = ['python3', os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    'prepublish_gate.py'),
            '--file', path, '--title-file', title_file, '--desc-file', desc_file,
            '--publish-at', publish_at]
if any(a == '--review-ok' for a in sys.argv[1:]):
    _pg_args.append('--review-ok')
if any(a == '--allow-dup-title' for a in sys.argv[1:]):
    _pg_args.append('--allow-dup')
_pg = subprocess.run(_pg_args, capture_output=True, text=True)
print(_pg.stdout.strip())
if _pg.returncode != 0:
    die('prepublish refused: ' + ((_pg.stdout.strip().splitlines() or [''])[0] or 'شرط من شروط النشر مااتحققش'))
size=os.path.getsize(path)
meta={"snippet":{"title":title,"description":desc,"categoryId":"28"},
      "status":{"privacyStatus":"private","publishAt":publish_at,
                "selfDeclaredMadeForKids":False,"containsSyntheticMedia":True}}
req=urllib.request.Request('https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status',
    data=json.dumps(meta).encode(),
    headers={'Authorization':'Bearer '+tok(),'Content-Type':'application/json; charset=UTF-8',
             'X-Upload-Content-Type':'video/mp4','X-Upload-Content-Length':str(size)})
loc=urllib.request.urlopen(req,timeout=60).headers['Location']
r=json.load(urllib.request.urlopen(urllib.request.Request(loc,data=open(path,'rb').read(),method='PUT',
    headers={'Content-Type':'video/mp4','Content-Length':str(size)}),timeout=600))
vid=r['id']
# A video is NOT 'done' until Paid promotion=No and AI use=Yes are read back
# in Studio after a reload. The API cannot return Paid promotion, so the row
# starts as needs_studio_confirm and only studio_confirm flips it to done.
row=[vid, r['snippet']['title'], 'PENDING', r['status'].get('publishAt',''),
     '✅' if 'الإفصاح' in desc else '❌', '✅' if 'قناة تعليمية' in desc else '❌',
     'paid=UNSET', 'ai=UNSET', 'needs_studio_confirm', '', 'ssim='+(ssim or ('waived:'+waiver if waiver else 'MISSING'))]
with open(LOG,'a',encoding='utf-8') as f: f.write('\t'.join(row)+'\n')
# السجل: بعد رفع ناجح بس، اكتب اليوم والسلوت في schedule/slots.json. من غير
# الكتابة دي الحارس الليلي بيفضل يقول «الجدول فاضي» — والرفع نفسه صح.
def _slot_tool():
    for p in (os.path.join(STATE, 'slot_record.py'),
              os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'tools', 'slot_record.py')):
        if os.path.isfile(p):
            return p
    return None
def _slots_path():
    for p in (os.environ.get('GCE_SLOTS') or '',
              'schedule/slots.json',
              os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'schedule', 'slots.json')):
        if p and os.path.isfile(p):
            return p
    return None
_tool, _slots = _slot_tool(), _slots_path()
if not _tool or not _slots:
    print('REFUSED: الفيديو اترفع (%s) والجدول ماتسجلش — أداة السجل %s، ملف الجدول %s'
          % (vid, _tool or 'مش موجودة', _slots or 'مش موجود'))
    sys.exit(3)
_sr = subprocess.run(['python3', _tool, '--from-publish-at', publish_at,
                      '--platform', 'youtube', '--path', _slots],
                     capture_output=True, text=True)
print(_sr.stdout.strip())
if _sr.returncode != 0:
    print('REFUSED: الفيديو اترفع (%s) والجدول ماتسجلش — %s'
          % (vid, (_sr.stdout or _sr.stderr).strip()[:200]))
    sys.exit(3)

print('UPLOADED', vid, '|', r['status'].get('publishAt'), '|', size, 'bytes')
print('STATUS needs_studio_confirm — set Paid promotion=No + AI use=Yes in Studio, reload, then run apply_confirm.py')
