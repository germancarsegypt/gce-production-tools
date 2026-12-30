"""تشغيل حلقة كاملة على ستوديو Lightning عبر SSH — الرندر على مورد تاني.

ليه: الرندر أطول خطوة في الإنتاج، ولما الساندبوكس مشغول أو واقع الخطوة بتقف.
الستوديو المجاني على Lightning بيعمل نفس الشغل بـ**٠ كريدت**، والوصول SSH عادي.

القياس (ستوديو CPU مجاني، ٤ كور): حلقة اختبار كاملة = **19.6 ثانية** رايحة جاية
(رفع 0.7 · رندر ~16 · تنزيل 0.6)، والناتج 1920×1080 · 30fps · h264+aac.

الاستخدام:
    python3 tools/lightning_run.py --ssh s_xxx@ssh.lightning.ai --pack ~/episodes/ep97 --out ~/rendered
    python3 tools/lightning_run.py --ssh ... --pack ~/ep97 --check        # فحص قبل الرفع
    python3 tools/lightning_run.py --ssh ... --cmd 'nproc; df -h /tmp'

الحلقة = مجلد فيه: cards.csv · lines.txt · vo/ (wav + durations.csv).
اللي بيتنزّل: mp4 + كل الـsidecars اللي render30 بيكتبها (cards.json · qc.json · timing).

المفتاح في ~/.ssh/gce_lightning (أو LIGHTNING_SSH_KEY) — **مفيش مفتاح في الريبو**.
"""
import argparse
import json
import os
import shlex
import subprocess
import sys
import time

DEFAULT_SSH = os.environ.get('LIGHTNING_SSH', '')
SSH_KEY = os.environ.get('LIGHTNING_SSH_KEY', os.path.expanduser('~/.ssh/gce_lightning'))
REPO_REMOTE = '~/gce'
# الـpython الافتراضي في الستوديو عبر SSH مش فيه PIL/numpy — اللي فيه هو بيئة الستوديو.
REMOTE_PY = os.environ.get('LIGHTNING_PY',
                           '/home/zeus/miniconda3/envs/cloudspace/bin/python3')
REQUIRED = [('cards.csv', 'كروت الحلقة'), ('lines.txt', 'السطور'), ('vo', 'الصوت')]
# الـsidecars اللي بترجع مع الفيديو — قايمة واحدة، عشان ملف يتنسى ما يبقاش عيب صامت.
# `wer` فيها: رقم فحص الصوت لازم يسافر مع الحلقة، مش يفضل في الطرفية.
SIDECARS = ['{ep}_final.mp4', '{ep}_cards.json', '{ep}_qc.json', '{ep}_timing.json',
            '{ep}_wer.json']


def ssh_base(host):
    return ['ssh', '-i', SSH_KEY, '-o', 'StrictHostKeyChecking=no',
            '-o', 'UserKnownHostsFile=/dev/null', '-o', 'ConnectTimeout=20',
            '-o', 'ServerAliveInterval=15', host]


def remote(host, cmd, timeout=3600):
    t0 = time.time()
    r = subprocess.run(ssh_base(host) + [cmd], capture_output=True, text=True, timeout=timeout)
    return {'rc': r.returncode, 'out': r.stdout, 'err': r.stderr,
            'seconds': round(time.time() - t0, 1)}


def push(host, local, dest, timeout=1800):
    """tar فوق ssh — rsync مش مسطب على الستوديو (بيرجع 12)."""
    t0 = time.time()
    tar = subprocess.run(['tar', 'cz', '-C', local, '.'], capture_output=True, timeout=timeout)
    r = subprocess.run(ssh_base(host) + ['mkdir -p %s && tar xz -C %s' % (dest, dest)],
                       input=tar.stdout, capture_output=True, timeout=timeout)
    return {'rc': r.returncode, 'err': (r.stderr or b'')[:300].decode('utf8', 'replace'),
            'seconds': round(time.time() - t0, 1)}


def pull_dir(host, remote_dir, local_dir, timeout=1800):
    t0 = time.time()
    r = subprocess.run(ssh_base(host) + ['tar cz -C %s .' % remote_dir],
                       capture_output=True, timeout=timeout)
    if r.returncode != 0:
        return {'rc': r.returncode, 'err': (r.stderr or b'')[:300].decode('utf8', 'replace'),
                'seconds': round(time.time() - t0, 1)}
    os.makedirs(local_dir, exist_ok=True)
    x = subprocess.run(['tar', 'xz', '-C', local_dir], input=r.stdout, capture_output=True)
    return {'rc': x.returncode, 'seconds': round(time.time() - t0, 1)}


def check_pack(pack):
    """إيه اللي ناقص في مجلد الحلقة قبل ما نرفع أي حاجة."""
    missing = []
    for name, label in REQUIRED:
        p = os.path.join(pack, name)
        if not os.path.exists(p):
            missing.append({'item': name, 'label': label})
    # الصوت بيتحدد من vo/manifest.json مش من البحث في المجلد. صوت مش موثّق
    # مش بيترفع أصلاً — الرندر البعيد بيفحص كمان، بس الأحسن نوقف قبل الرفع.
    wavs = 0
    try:
        import vo_manifest as VM
        ok_vo, problems, man = VM.verify(pack)
        wavs = len((man or {}).get('lines') or [])
        if not ok_vo:
            missing.append({'item': 'vo/manifest.json',
                            'label': ' · '.join(problems)[:400]})
    except Exception as e:  # noqa: BLE001 — سبب المانيفست لازم يبان، مش يتحول لاستثناء
        missing.append({'item': 'vo_manifest', 'label': str(e)[:200]})
    # فحص الصوت بيتعمل هنا (المكنة اللي فيها المفتاح) قبل أي رفع — الرندر البعيد
    # بياخد GCE_VOICE_QC=off لأنه مش هيقدر يوصّل Groq. والرقم بيتكتب في إيصال،
    # لأن الرندر البعيد مش بيرجّعه: من غير الإيصال الرقم بيضيع مع الرن.
    wer = None
    import voice_qc_switch as VQS2
    _skip, _why = VQS2.decision(sys.argv)
    if not missing and not _skip:
        wer_out = os.path.join(pack, 'wer.json')
        qc = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'wer.py'),
                             '--ep', pack,
                             '--max-line-wer', os.environ.get('GCE_VOICE_QC_LINE_MAX', '0.8'),
                             '--max-wer', os.environ.get('GCE_VOICE_QC_MAX', '0.6'),
                             '--out', wer_out],
                            capture_output=True, text=True)
        if qc.returncode != 0:
            missing.append({'item': 'voice_qc',
                            'label': ('الصوت مش مطابق للسكربت' if qc.returncode == 3
                                      else 'فحص الصوت مش قادر يشتغل') +
                                     ': ' + ((qc.stdout or qc.stderr or '').strip().splitlines() or [''])[-1][:200]})
        elif not os.path.exists(wer_out):
            missing.append({'item': 'wer.json',
                            'label': 'فحص الصوت عدّى والرقم مش متسجل — مش هرندر من غير رقم'})
        else:
            try:
                import json as _j
                w = _j.load(open(wer_out, encoding='utf-8'))
                wer = {'wer': w.get('wer'), 'wer_named': w.get('wer_named'),
                       'lines': w.get('lines'), 'model': w.get('model'),
                       'worst_line': w.get('worst_line')}
            except Exception as e:  # noqa: BLE001
                missing.append({'item': 'wer.json', 'label': 'الإيصال مش مقروء: %s' % str(e)[:120]})
    return {'pack': pack, 'ok': not missing, 'missing': missing, 'wavs': wavs,
            'wer': wer}


def render(host, pack, out, base='/tmp/gce_render', keep=False):
    """ارفع الحلقة → ارندر على Lightning → نزّل mp4 + الـsidecars. بيرجّع سجل المراحل."""
    pack = os.path.abspath(pack)
    out = os.path.abspath(out)
    ep = os.path.basename(pack.rstrip('/'))
    remote_dir = '%s/%s' % (base.rstrip('/'), ep)
    log = {'ep': ep, 'pack': pack, 'out': out, 'ssh': host, 'remote_dir': remote_dir,
           'started': time.strftime('%Y-%m-%dT%H:%M:%S'), 'stages': {}}

    chk = check_pack(pack)
    log['check'] = chk
    if not chk['ok']:
        log['ok'] = False
        log['why'] = 'الحلقة ناقصة حاجات — مش هرفعها'
        return log

    t0 = time.time()
    log['stages']['clean'] = remote(host, 'rm -rf %s && mkdir -p %s' % (remote_dir, remote_dir))
    log['stages']['push'] = push(host, pack, remote_dir)
    log['stages']['render'] = remote(
        host, 'cd %s && GCE_VOICE_QC=off %s %s/tools/render30.py %s 2>&1 | tail -6'
        % (REPO_REMOTE, REMOTE_PY, REPO_REMOTE, remote_dir), timeout=5400)
    # render30 بيكتب في out/ جوه الريبو (مش جوه مجلد الحلقة)
    out_remote = '%s/out' % REPO_REMOTE
    pull_remote = '%s/out_pull' % remote_dir
    copies = ' '.join('{o}/' + sc.format(ep=ep) for sc in SIDECARS)
    cmd = ('mkdir -p {pd} && cp -f ' + copies + ' {pd}/ 2>/dev/null; '
           'cp -rf {o}/title_frames {pd}/ 2>/dev/null; ls {pd}').format(
        pd=pull_remote, o=out_remote, ep=ep)
    log['stages']['collect'] = remote(host, cmd)
    log['stages']['pull'] = pull_dir(host, remote_dir + '/out_pull', out)
    log['seconds'] = round(time.time() - t0, 1)

    # رقم فحص الصوت: من الفحص المحلي (قبل الرفع) أو من إيصال الرندر لو رجع.
    # واحد منهم لازم يكون موجود — حلقة بترجع من غير رقم = تقرير من غير المعلومة.
    log['wer'] = chk.get('wer')
    local_wer = os.path.join(out, '%s_wer.json' % ep)
    try:
        import json as _j
        if log['wer'] is None and os.path.exists(local_wer):
            w = _j.load(open(local_wer, encoding='utf-8'))
            log['wer'] = {'wer': w.get('wer'), 'wer_named': w.get('wer_named'),
                          'lines': w.get('lines'), 'model': w.get('model'),
                          'worst_line': w.get('worst_line')}
        if log['wer'] is not None:
            os.makedirs(out, exist_ok=True)
            with open(local_wer, 'w', encoding='utf-8') as fh:
                _j.dump(dict(log['wer'], episode=ep), fh, ensure_ascii=False, indent=1)
    except Exception as e:  # noqa: BLE001
        log['wer_error'] = str(e)[:200]
    if log['wer'] is None:
        log['wer_missing'] = True
        print('تحذير: مفيش رقم WER للحلقة %s — التقرير هيطلع من غير الرقم' % ep, file=sys.stderr)

    local_mp4 = os.path.join(out, '%s_final.mp4' % ep)
    log['video'] = local_mp4 if os.path.exists(local_mp4) else None
    if log['video']:
        log['video_bytes'] = os.path.getsize(log['video'])
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                                'stream=codec_name,width,height,r_frame_rate', '-of',
                                'csv=p=0', local_mp4], capture_output=True, text=True)
        log['probe'] = probe.stdout.strip()
    log['ok'] = bool(log['video'])
    if not keep:
        remote(host, 'rm -rf %s' % remote_dir)
        log['cleaned'] = True
    log['files'] = sorted(os.listdir(out)) if os.path.isdir(out) else []
    return log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ssh', default=DEFAULT_SSH, help='user@host للستوديو')
    ap.add_argument('--cmd', default=None, help='أمر يتنفذ على الستوديو')
    ap.add_argument('--pack', default=None, help='مجلد الحلقة الكامل')
    ap.add_argument('--out', default=None, help='مجلد تنزيل الناتج')
    ap.add_argument('--check', action='store_true', help='افحص الحلقة بس، من غير رفع')
    ap.add_argument('--keep', action='store_true', help='سيب ملفات الحلقة على الستوديو')
    ap.add_argument('--base', default='/tmp/gce_render', help='مجلد الشغل على الستوديو')
    ap.add_argument('--log', default=None, help='اكتب سجل المراحل JSON هنا')
    a = ap.parse_args()

    if a.pack and a.check:
        c = check_pack(os.path.abspath(a.pack))
        print(json.dumps(c, ensure_ascii=False, indent=1))
        return 0 if c['ok'] else 1
    if not a.ssh:
        print('محتاج --ssh أو LIGHTNING_SSH (زي s_xxxx@ssh.lightning.ai)')
        return 2
    if a.cmd:
        r = remote(a.ssh, a.cmd)
        print(r['out'] or r['err'])
        return r['rc']
    if not a.pack or not a.out:
        print('محتاج --pack و--out (أو --check للفحص بس)')
        return 2

    log = render(a.ssh, a.pack, a.out, a.base, a.keep)
    for name, st in log.get('stages', {}).items():
        print('%-8s rc=%s %ss' % (name, st.get('rc'), st.get('seconds')))
    r = log.get('stages', {}).get('render', {})
    if r.get('out'):
        print(r['out'].strip()[-400:])
    if log.get('video'):
        print('الفيديو: %s (%s بايت) · %s' % (log['video'], log.get('video_bytes'),
                                              log.get('probe')))
        print('ملفات نزلت: %s' % ', '.join(log.get('files') or []))
    else:
        print('مفيش فيديو. السبب: %s' % (log.get('why') or 'راجع سجل المراحل'))
    print('المجموع: %ss' % log.get('seconds'))
    if a.log:
        with open(a.log, 'w', encoding='utf-8') as f:
            json.dump(log, f, ensure_ascii=False, indent=1)
        print('السجل:', a.log)
    return 0 if log.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
