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
# TITLE/DESC GATE (main, 28 Dec 22:16): empty, clock-time or duplicate titles and
# empty descriptions stop the upload here, with a message naming the field.
_gate = ['python3', os.path.join(STATE, 'title_gate.py'),
         '--title-file', title_file, '--desc-file', desc_file]
if any(a == '--allow-dup-title' for a in sys.argv[1:]):
    _gate.append('--allow-dup')
_g = subprocess.run(_gate, capture_output=True, text=True)
print(_g.stdout.strip())
if _g.returncode != 0:
    die('title/description gate refused: ' + (_g.stdout.strip().splitlines()[0] if _g.stdout.strip() else 'see stderr'))
if 'الإفصاح' not in desc: die('description is missing the AI disclosure line')
# Non-affiliation: the house line is «قناة تعليمية ...». Main supplied a different
# wording for ep40 on 28 Dec: «القناة مستقلة وليست تابعة لأي شركة سيارات ...».
# Accept either exact phrase; never a fuzzy match.
nonaff = ('قناة تعليمية' in desc) or ('القناة مستقلة' in desc and 'ليست تابعة' in desc)
if not nonaff: die('description is missing the non-affiliation line')
# Slot shape and slot availability come from the publish time itself (main,
# 29 Dec 12:37): orientation is decided by the slot, and the minute must be free
# in the live calendar read in this same run.
try:
    _t = datetime.datetime.fromisoformat(publish_at.replace('Z','+00:00')) + datetime.timedelta(hours=2)
    _slot, _date = _t.strftime('%H:%M'), _t.strftime('%Y-%m-%d')
except Exception:
    die('publish_at is not a readable ISO time: '+str(publish_at))
print('SLOT', _date, _slot, 'Cairo')
# AUDIO PRECONDITION (main, 29 Dec 20:48): every path, not just b3. Sample rate >= 44100
# and true peak <= -1.0 dBTP. A broken file is refused here with the exact fix command.
_pa=subprocess.run(['python3',os.path.join(STATE,'prep_audio.py'),path,'--check-only'],capture_output=True,text=True)
if _pa.returncode==2:
    die('audio precondition failed (sample rate / true peak): '+_pa.stdout.strip()+' -> run: python3 '+os.path.join(STATE,'prep_audio.py')+' '+path)
# AI DISCLOSURE PRECONDITION (main, 29 Dec 21:30): there is no way to add the
# label after posting, so it is checked before the upload, not after.
_lg=subprocess.run(['python3',os.path.join(STATE,'label_gate.py'),'--check','--platform','youtube'],
                   capture_output=True,text=True)
if _lg.returncode!=0: die(_lg.stdout.strip() or 'AI label gate refused')
print(_lg.stdout.strip())
# gate1 مقصود إنه يفضل مسار ثابت بره مجلد الحالة (main، 29 ديسمبر): ده الملف
# اللي كل الوكلاء بينادوه، ونقله اتلغى. مفيش GCE_STATE هنا — عن قصد.
# WER RECEIPT PRECONDITION (main، 28 ديسمبر): الفيديو مش بيتنشر من غير رقم فحص
# صوت مقاس على حلقة كاملة. كان بيطلع عادي لو الفحص اتخطى أو الرندر جاي من مسار
# تاني — الإيصال كان في ملف محدش بيسأله وقت الرفع.
_wg=subprocess.run(['python3',os.path.join(STATE,'wer_receipt_gate.py'),'--file',path],
                   capture_output=True,text=True)
print(_wg.stdout.strip())
if _wg.returncode!=0:
    die('WER receipt refused: '+(_wg.stdout.strip() or _wg.stderr.strip() or 'بوابة رقم فحص الصوت رفضت'))
gate_cmd=['python3','/downloads/gate1.py',path,'--slot='+_slot,'--date='+_date]
if ssim is not None: gate_cmd.append('--ssim='+ssim)
if waiver is not None: gate_cmd.append('--ssim-waiver='+waiver)
g = subprocess.run(gate_cmd, capture_output=True, text=True)
if g.returncode==2 or (g.returncode==0 and 'REVIEW' in g.stdout):
    if '--review-ok' not in sys.argv[1:]:
        die('gate1 REVIEW (archive match 0.85-0.95) - main decides; rerun with --review-ok only after his go-ahead: '+g.stdout.strip()[-160:])
    print('REVIEW accepted on main\'s go-ahead')
if g.returncode!=0 and g.returncode!=2: die('gate1 did not PASS: '+g.stdout.strip()[-160:])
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
print('UPLOADED', vid, '|', r['status'].get('publishAt'), '|', size, 'bytes')
print('STATUS needs_studio_confirm — set Paid promotion=No + AI use=Yes in Studio, reload, then run apply_confirm.py')
