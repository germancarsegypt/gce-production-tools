#!/usr/bin/env python3
"""Hard AI-disclosure gate (main, 29 Dec 21:30).

Learned the hard way on 29 Dec: three published TikTok posts had no AI label,
and there is NO way to add it after posting (TikTok documents only pre-post
paths and says the label cannot be removed after posting; Studio's row menu
offers Delete only). So the check has to run BEFORE the post exists.

Modes
  record : label_gate.py --platform tiktok --post-id <id> --aria-checked true|false
           Writes a row to ai_label.tsv and exits 3 when the switch was not on.
  check  : label_gate.py --check --platform tiktok [--max-age-min 120]
           Requires a recorded checked=true row newer than max-age. Exit 3 if none.
           label_gate.py --check --platform youtube
           Requires containsSyntheticMedia:True in the upload payload. Exit 3 if gone.
"""
import argparse, datetime, os, sys

# مجلد الحالة: البيئة الأول، والافتراضي هو المسار القديم بالحرف (main، 30 ديسمبر).
STATE = os.environ.get('GCE_STATE', '/downloads/gce_state')

LOG = os.path.join(STATE, 'ai_label.tsv')
UP = [os.path.join(STATE, 'upload.py'), os.path.join(STATE, 'upload2.py'),
      os.path.join(STATE, 'upload_gate.py')]

def rows():
    if not os.path.exists(LOG):
        return []
    out = []
    for line in open(LOG, encoding='utf-8'):
        p = line.rstrip('\n').split('\t')
        if len(p) >= 4 and p[0] and not p[0].startswith('#'):
            out.append(p)
    return out

def record(platform, post_id, checked):
    ts = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write('\t'.join([ts, platform, post_id or '-', checked]) + '\n')
    if checked != 'true':
        print('REFUSED: AI label switch is not ON for ' + platform + ' ' + (post_id or '?'))
        sys.exit(3)
    print('OK ai_label recorded', platform, post_id, checked)

def check(platform, max_age_min):
    if platform == 'youtube':
        missing = []
        for p in UP:
            if os.path.exists(p):
                s = open(p, encoding='utf-8').read()
                if 'containsSyntheticMedia' not in s:
                    missing.append(os.path.basename(p))
        if missing:
            print('REFUSED: AI disclosure flag missing from ' + ', '.join(missing))
            sys.exit(3)
        print('OK youtube payload carries containsSyntheticMedia=True')
        return
    now = datetime.datetime.now()
    for r in reversed(rows()):
        if r[1] != platform:
            continue
        try:
            age = (now - datetime.datetime.strptime(r[0], '%Y-%m-%d %H:%M:%S')).total_seconds() / 60.0
        except Exception:
            continue
        if age > max_age_min:
            break
        if r[3] == 'true':
            print('OK ai_label verified %d min ago (post %s)' % (int(age), r[2]))
            return
        print('REFUSED: latest recorded label check for %s was NOT on (%s, %s)' % (platform, r[2], r[0]))
        sys.exit(3)
    print('REFUSED: no AI label verification recorded for %s in the last %d min - '
          'run: label_gate.py --platform %s --post-id <id> --aria-checked true' % (platform, max_age_min, platform))
    sys.exit(3)

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--platform', required=True, choices=['tiktok', 'youtube'])
    ap.add_argument('--post-id')
    ap.add_argument('--aria-checked', choices=['true', 'false'])
    ap.add_argument('--max-age-min', type=int, default=120)
    a = ap.parse_args()
    if a.check:
        check(a.platform, a.max_age_min)
    else:
        if a.aria_checked is None:
            print('REFUSED: --aria-checked true|false is required to record')
            sys.exit(3)
        record(a.platform, a.post_id, a.aria_checked)
