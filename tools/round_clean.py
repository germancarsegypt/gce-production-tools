"""تنضيف أول كل جولة — أي عملية سايبة من جولة فاتت بتلوّث كل قياس بعدها.

اللي حصل: جولة سبت ٤ عمليات tesseract شغالة على الستوديو، فالجولة اللي بعدها
قاسـت ١٤٤ ث والرقم الحقيقي ١٦ ث. **اللي بيقيس التزاحم كان هو مصدر التزاحم.**

    python3 tools/round_clean.py                 # محلي بس
    python3 tools/round_clean.py --studio        # محلي + الستوديو عبر SSH

بيقتل بس العمليات المعروفة بتاعتنا (tesseract · ffmpeg · ffprobe · سكربتات
render/text_gate/lightning_run · سكربتات ab). **مابيلمسش** الـtools CLI ولا
أي عملية تانية على الجهاز. بيطبع الـload قبل وبعد، ولو لسه عالي بيقول كده
بصراحة بدل ما القياس يعدي ملوّث.
"""
import argparse
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PATTERNS = ['tesseract', 'ffmpeg', 'ffprobe',
            'text_gate.py', 'render30.py', 'lightning_run.py',
            'ab.sh', 'ab2.sh']
KEEP_PID = {os.getpid(), os.getppid()}


def load():
    try:
        with open('/proc/loadavg') as f:
            return f.read().split()[:3]
    except OSError:
        return ['?', '?', '?']


def pids(pattern):
    r = subprocess.run(['pgrep', '-f', pattern], capture_output=True, text=True)
    out = []
    for line in r.stdout.split():
        try:
            pid = int(line)
        except ValueError:
            continue
        if pid in KEEP_PID:
            continue
        out.append(pid)
    return out


def sweep(dry=False):
    killed = {}
    for pat in PATTERNS:
        got = pids(pat)
        if not got:
            continue
        if not dry:
            for pid in got:
                try:
                    os.kill(pid, 9)
                except OSError:
                    pass
        killed[pat] = len(got)
    return killed


def studio_sweep(host, dry=False):
    import lightning_run as LR
    cmd = ('for p in %s; do pkill -9 -f "$p" 2>/dev/null; done; '
           'sleep 2; echo "load_after=$(cut -d" " -f1-3 /proc/loadavg)"; '
           'ps -eo pcpu,comm --sort=-pcpu | head -3' % ' '.join(PATTERNS))
    if dry:
        cmd = 'cat /proc/loadavg; ps -eo pcpu,comm --sort=-pcpu | head -3'
    r = LR.remote(host, cmd, timeout=120)
    return {'rc': r['rc'], 'out': (r['out'] or r['err']).strip()[:400]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--studio', action='store_true', help='نضّف الستوديو كمان')
    ap.add_argument('--ssh', default=os.environ.get('LIGHTNING_SSH', ''))
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--wait-idle', type=int, default=0,
                    help='استنى لحد ما load دقيقة يبقى أقل من الرقم ده (ثانية×٦٠)')
    a = ap.parse_args()

    before = load()
    killed = sweep(a.dry)
    after = load()
    print('محلي: load قبل %s → بعد %s' % ('/'.join(before), '/'.join(after)))
    print('محلي: اتنضّف %s' % (killed or 'مفيش حاجة سايبة'))

    if a.studio:
        host = a.ssh
        if not host and os.path.exists(os.path.expanduser('~/.gce/lightning_ssh')):
            host = open(os.path.expanduser('~/.gce/lightning_ssh')).read().strip()
        if not host:
            print('ستوديو: مفيش عنوان (LIGHTNING_SSH أو ~/.gce/lightning_ssh)')
        else:
            print('ستوديو:', studio_sweep(host, a.dry))

    if a.wait_idle:
        for _ in range(a.wait_idle):
            l1 = float(load()[0])
            if l1 < 2.0:
                break
            time.sleep(60)
        print('محلي: load بعد الانتظار %s' % '/'.join(load()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
