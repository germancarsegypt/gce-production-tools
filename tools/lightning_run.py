"""تشغيل خطوة على Lightning عبر SSH — الرندر على مورد تاني غير الساندبوكس.

ليه: الرندر هو أطول خطوة في الإنتاج، ولما الساندبوكس بيبقى مشغول أو واقع الخطوة
بتقف. الستوديو المجاني على Lightning بيعمل نفس الشغل بـ**٠ كريدت**، والوصول ليه
SSH عادي — مش API key.

القياس على ستوديو CPU مجاني (٤ كور): render30 لعملة اختبار = **25.5 ثانية**،
والناتج 1920×1080 · 30fps · h264+aac.

الاستخدام:
    python3 tools/lightning_run.py --pack /path/pack --out /path/out
    python3 tools/lightning_run.py --cmd 'nvidia-smi || nproc'

العنوان بياخده من --ssh أو من LIGHTNING_SSH. الستوديو بيرجع لنفس العنوان طول ما
هو شغال؛ لو اتعمل من الأول العنوان بيتغير.
"""
import argparse
import os
import shlex
import subprocess
import sys
import time

DEFAULT_SSH = os.environ.get('LIGHTNING_SSH', '')
SSH_KEY = os.environ.get('LIGHTNING_SSH_KEY', os.path.expanduser('~/.ssh/gce_lightning'))
REPO_REMOTE = '~/gce'
# الـpython الافتراضي في الستوديو (عبر SSH) مش فيه PIL/numpy — اللي فيه هو بيئة
# الستوديو. من غير المسار ده كل خطوة بتقع بـModuleNotFoundError.
REMOTE_PY = os.environ.get('LIGHTNING_PY',
                           '/home/zeus/miniconda3/envs/cloudspace/bin/python3')


def ssh_base(host):
    return ['ssh', '-i', SSH_KEY, '-o', 'StrictHostKeyChecking=no',
            '-o', 'UserKnownHostsFile=/dev/null', '-o', 'ConnectTimeout=20',
            '-o', 'ServerAliveInterval=15', host]


def remote(host, cmd, timeout=1800):
    t0 = time.time()
    r = subprocess.run(ssh_base(host) + [cmd], capture_output=True, text=True,
                       timeout=timeout)
    return {'rc': r.returncode, 'out': r.stdout, 'err': r.stderr,
            'seconds': round(time.time() - t0, 1)}


def _ssh_e(host):
    """سطر ssh واحد لـrsync -e. قبل كده كان بيتجمّع غلط وrsync بيرجع 12."""
    return 'ssh -i %s -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null ' \
           '-o ConnectTimeout=20' % shlex.quote(SSH_KEY)


def push(host, local, dest, timeout=1800):
    """tar فوق ssh — rsync مش مسطب على الستوديو (rc=12)."""
    t0 = time.time()
    tar = subprocess.run(['tar', 'cz', '-C', local, '.'], capture_output=True, timeout=timeout)
    r = subprocess.run(ssh_base(host) + ['mkdir -p %s && tar xz -C %s' % (dest, dest)],
                       input=tar.stdout, capture_output=True, timeout=timeout)
    return {'rc': r.returncode, 'err': (r.stderr or b'')[:300].decode('utf8', 'replace'),
            'seconds': round(time.time() - t0, 1)}


def pull(host, remote_path, local_dir, timeout=1800):
    t0 = time.time()
    r = subprocess.run(ssh_base(host) + ['tar cz -C %s %s' % (os.path.dirname(remote_path),
                                                             os.path.basename(remote_path))],
                       capture_output=True, timeout=timeout)
    if r.returncode != 0:
        return {'rc': r.returncode, 'err': (r.stderr or b'')[:300].decode('utf8', 'replace'),
                'seconds': round(time.time() - t0, 1)}
    x = subprocess.run(['tar', 'xz', '-C', local_dir], input=r.stdout, capture_output=True)
    return {'rc': x.returncode, 'seconds': round(time.time() - t0, 1)}


def render(host, pack, out, remote_dir='/tmp/gce_render'):
    """ارفع الباك → ارندر على Lightning → نزّل الفيديو. بيرجّع أرقام كل مرحلة."""
    pack = os.path.abspath(pack)
    out = os.path.abspath(out)
    os.makedirs(out, exist_ok=True)
    ep = os.path.basename(pack.rstrip('/'))
    res = {'pack': pack, 'ep': ep}

    res['mkdir'] = remote(host, 'mkdir -p %s' % remote_dir)
    res['push'] = push(host, pack, remote_dir + '/')
    res['render'] = remote(host, 'cd %s && %s %s/tools/render30.py %s 2>&1 | tail -5'
                           % (REPO_REMOTE, REMOTE_PY, REPO_REMOTE, remote_dir), timeout=3600)
    # render30 بيكتب <اسم المجلد>_final.mp4 — مش اسم الباك المحلي
    # render30 بيكتب في out/ جوه الريبو (مش جوه مجلد الحلقة) — اتأكدت على الستوديو
    final = '%s/out/%s_final.mp4' % (REPO_REMOTE, os.path.basename(remote_dir.rstrip('/')))
    res['size'] = remote(host, 'ls -l %s 2>/dev/null | awk "{print \\$5}"' % final)
    if res['size']['out'].strip():
        res['pull'] = pull(host, final, out)
        res['local'] = os.path.join(out, os.path.basename(final))
    res['total_seconds'] = round(sum(v.get('seconds', 0) for v in res.values()
                                     if isinstance(v, dict)), 1)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ssh', default=DEFAULT_SSH, help='user@host للستوديو')
    ap.add_argument('--cmd', default=None, help='أمر يتنفذ على الستوديو')
    ap.add_argument('--pack', default=None, help='مجلد حلقة (cards.csv + lines.txt + vo)')
    ap.add_argument('--out', default=None, help='مجلد تنزيل الفيديو')
    ap.add_argument('--remote-dir', default='/tmp/gce_render')
    a = ap.parse_args()
    if not a.ssh:
        print('محتاج --ssh أو LIGHTNING_SSH (زي s_xxxx@ssh.lightning.ai)')
        return 2

    if a.cmd:
        r = remote(a.ssh, a.cmd)
        print(r['out'] or r['err'])
        return r['rc']

    if not a.pack or not a.out:
        print('محتاج --pack و--out للرندر')
        return 2

    r = render(a.ssh, a.pack, a.out, a.remote_dir)
    for k in ('mkdir', 'push', 'render', 'size', 'pull'):
        if k in r:
            print('%-7s rc=%s %ss' % (k, r[k].get('rc'), r[k].get('seconds')))
    if 'render' in r:
        print(r['render']['out'].strip()[-300:])
    if r.get('local'):
        print('الفيديو: %s (%d بايت)' % (r['local'], os.path.getsize(r['local'])))
    print('المجموع: %ss' % r['total_seconds'])
    return 0 if r.get('local') else 1


if __name__ == '__main__':
    sys.exit(main())
