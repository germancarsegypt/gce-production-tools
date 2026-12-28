"""أمر واحد: حلقة كاملة → رندر على Lightning → mp4 + سجل. من غير أي تدخل.

    python3 tools/render_remote.py --pack ~/episodes/ep97 --out ~/rendered

بيرجّع سطر واحد في الآخر: مسار الـmp4 وحجمه وثواني الرندر، أو سطر فشل واحد بالسبب.
كود الخروج 0 = فيديو نازل وبيتفتح. أي حاجة تانية = مفيش.

بيشتغل لوحده من غير أعلام:
  · الستوديو من ~/.gce/lightning_ssh (سطر واحد) أو LIGHTNING_SSH أو --ssh
  · لو الريبو مش موجود على الستوديو → بيستنسخه من GitHub (عام، مفيش توكن)
  · لو موجود → بيعمل pull قبل الرندر، عشان الكود يبقى آخر حاجة
  · السجل بيتكتب دايمًا جنب الـmp4: <out>/<ep>_render_log.json

الحلقة = مجلد فيه cards.csv · lines.txt · vo/ (wav + durations.csv).
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lightning_run as LR

HERE = os.path.dirname(os.path.abspath(__file__))
SSH_FILE = os.path.expanduser('~/.gce/lightning_ssh')
REPO_URL = 'https://github.com/germancarsegypt/gce-production-tools.git'


def resolve_host(arg):
    if arg:
        return arg, '--ssh'
    if os.environ.get('LIGHTNING_SSH'):
        return os.environ['LIGHTNING_SSH'], 'LIGHTNING_SSH'
    if os.path.exists(SSH_FILE):
        with open(SSH_FILE, encoding='utf-8') as f:
            host = f.read().strip()
        if host:
            return host, SSH_FILE
    return None, None


def bootstrap(host, repo_remote=LR.REPO_REMOTE, sync=True):
    """الستوديو الجديد مفيهوش الريبو. الأمر الواحد لازم يعمل ده لوحده."""
    probe = LR.remote(host, 'test -f %s/tools/render30.py && echo yes || echo no' % repo_remote,
                      timeout=120)
    if probe['rc'] != 0:
        return {'ok': False, 'why': 'مش قادر أوصل للستوديو', 'err': probe['err'][:300]}
    if 'yes' not in probe['out']:
        clone = LR.remote(host, 'git clone --depth 1 %s %s 2>&1 | tail -2' % (REPO_URL, repo_remote),
                          timeout=900)
        if clone['rc'] != 0 or 'fatal' in (clone['out'] or ''):
            return {'ok': False, 'why': 'الاستنساخ فشل', 'out': clone['out'][:300]}
        return {'ok': True, 'did': 'clone', 'out': clone['out'].strip()[:200]}
    if not sync:
        return {'ok': True, 'did': 'skip'}
    pull = LR.remote(host, 'cd %s && git pull -q --ff-only 2>&1 | tail -2; git log --oneline -1'
                     % repo_remote, timeout=300)
    return {'ok': pull['rc'] == 0, 'did': 'pull',
            'out': (pull['out'] or '').strip()[:200], 'err': pull['err'][:200]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pack', required=True, help='مجلد الحلقة')
    ap.add_argument('--out', required=True, help='مجلد نزول الـmp4 والسجل')
    ap.add_argument('--ssh', default=None)
    ap.add_argument('--no-sync', action='store_true', help='متحدّثش كود الستوديو')
    ap.add_argument('--keep', action='store_true', help='سيب ملفات الحلقة على الستوديو')
    a = ap.parse_args()

    host, src = resolve_host(a.ssh)
    if not host:
        print('فشل: مفيش ستوديو. حط العنوان في ~/.gce/lightning_ssh أو LIGHTNING_SSH.')
        return 2

    pack = os.path.abspath(os.path.expanduser(a.pack))
    out = os.path.abspath(os.path.expanduser(a.out))
    ep = os.path.basename(pack.rstrip('/'))

    chk = LR.check_pack(pack)
    if not chk['ok']:
        print('فشل: %s ناقصة — %s' % (ep, ' · '.join(m['item'] for m in chk['missing'])))
        return 1

    # مستوى السطور الصوتية قبل الرندر — تقرير بس، مابيوقفش حاجة.
    # السطر اللي أعلى من باقي الحلقة بيبان في الفيديو، وملف الفيديو كوحدة واحدة
    # بيطلع -14 LUFS ومحدش بياخد باله.
    vo = os.path.join(pack, 'vo')
    vo_report = None
    if os.path.isdir(vo):
        vo_json = os.path.join(out, '%s_vo_levels.json' % ep)
        os.makedirs(out, exist_ok=True)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'vo_levels.py'),
                            '--pack', pack, '--out', vo_json],
                           capture_output=True, text=True)
        vo_report = {'rc': r.returncode, 'out': (r.stdout or '').strip()[:400],
                     'json': vo_json if os.path.exists(vo_json) else None}
        if r.stdout:
            print(r.stdout.strip().splitlines()[0], flush=True)

    boot = bootstrap(host, sync=not a.no_sync)
    if not boot['ok']:
        print('فشل: الستوديو — %s (%s)' % (boot.get('why'), (boot.get('err') or '')[:120]))
        return 1

    log = LR.render(host, pack, out, keep=a.keep)
    log['studio'] = host
    log['vo_levels'] = vo_report
    log['bootstrap'] = boot
    os.makedirs(out, exist_ok=True)
    log_path = os.path.join(out, '%s_render_log.json' % ep)
    with open(log_path, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=1)

    if log.get('ok'):
        print('تم: %s · %s ميجا · رندر %s ث · سجل %s'
              % (log['video'], round(log.get('video_bytes', 0) / 1048576, 1),
                 log.get('seconds'), log_path))
        return 0
    why = log.get('why') or 'مفيش mp4 نزل'
    stages = log.get('stages', {})
    bad = [k for k, v in stages.items() if v.get('rc')]
    if bad:
        why += ' · مراحل وقعت: %s' % ', '.join(bad)
    print('فشل: %s · %s' % (ep, why))
    print('السجل: %s' % log_path)
    return 1


if __name__ == '__main__':
    sys.exit(main())
