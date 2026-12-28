"""تأخير جيت هاب: المجدول مقابل اللي حصل فعلًا — كل يوم، برقم.

    python3 tools/actions_delay.py                 # آخر ١٠ أيام
    python3 tools/actions_delay.py --workflow tool-suite.yml --days 14

بيقرا runs الـAPI ويطبع لكل يوم: الوقت المجدول (٠٢:٣٠ UTC)، أول تشغيل فعلي،
والتأخير بالدقايق. الهدف مش الشكوى — الهدف إن يبان الرقم قبل ما يبقى عادة،
ولو عدّى ساعتين بشكل مستمر يبقى ده دليل إن الجدولة نفسها مش مناسبة.

التوكن: ~/.gce/gh_token أو GITHUB_TOKEN في البيئة.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys

REPO = 'germancarsegypt/gce-production-tools'
TOKEN_FILE = os.path.expanduser('~/.gce/gh_token')


def token():
    t = os.environ.get('GITHUB_TOKEN')
    if t:
        return t.strip()
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE) as f:
            return f.read().strip()
    return None


def api(path, tok):
    r = subprocess.run(['curl', '-s', '-H', 'Authorization: Bearer %s' % tok,
                        '-H', 'Accept: application/vnd.github+json',
                        'https://api.github.com' + path], capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {'error': (r.stdout or r.stderr)[:200]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workflow', default='tool-suite.yml')
    ap.add_argument('--days', type=int, default=10)
    ap.add_argument('--scheduled-utc', default='01:30', help='وقت الكرون المجدول UTC')
    a = ap.parse_args()

    tok = token()
    if not tok:
        print('مفيش توكن (GITHUB_TOKEN أو ~/.gce/gh_token)')
        return 2
    d = api('/repos/%s/actions/workflows/%s/runs?per_page=100' % (REPO, a.workflow), tok)
    runs = d.get('workflow_runs') or []
    if not runs:
        print('مفيش runs أو خطأ:', str(d)[:200])
        return 1

    hh, mm = (int(x) for x in a.scheduled_utc.split(':'))
    by_day = {}
    for r in runs:
        if r.get('event') != 'schedule':
            continue
        created = dt.datetime.strptime(r['created_at'], '%Y-%m-%dT%H:%M:%SZ')
        day = created.date()
        sched = dt.datetime.combine(day, dt.time(hh, mm))
        delay = int((created - sched).total_seconds() // 60)
        if day not in by_day or delay < by_day[day][0]:
            by_day[day] = (delay, r['id'], r.get('conclusion'))
    if not by_day:
        print('مفيش تشغيلات مجدولة في آخر %d run' % len(runs))
        return 1

    days = sorted(by_day)[-a.days:]
    print('| اليوم | التأخير | الحكم |')
    print('|---|---|---|')
    over = 0
    for day in days:
        delay, rid, concl = by_day[day]
        flag = 'عدّى ساعتين' if delay > 120 else ''
        over += 1 if delay > 120 else 0
        print('| %s | %d دقيقة | %s |' % (day, delay, flag or (concl or '—')))
    print('\nأيام عدّت ساعتين: %d من %d' % (over, len(days)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
