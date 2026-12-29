"""تخزين الملفات على Hugging Face — خطوة التخزين في البايب لاين.

ليه: الأرشيف والمخرجات محتاجة مكان تاني غير الجهاز اللي بيشتغل. Hugging Face
بيدّي مستودع خاص مجاني، والكتابة فيه **مجرّبة** (مش مفترضة):

    رفع 20 كيلو   → 1.8 ثانية
    تنزيل تاني   → نفس الـMD5 بالحرف

التوكن بيتقري من بره الريبو (~/.gce/hf_token أو HF_TOKEN)، والأداة بترفض تشتغل
لو لقت التوكن جوه الريبو.

الاستخدام:
    python3 tools/storage.py --put out/ep97_final.mp4 --repo <user>/<repo> --name ep97/final.mp4
    python3 tools/storage.py --get ep97/final.mp4 --repo <user>/<repo> --out /tmp/
    python3 tools/storage.py --ls --repo <user>/<repo>
    python3 tools/storage.py --check

البدائل اللي اتفحصت:
    Cloudflare R2   → مش مفعّل على الحساب ({"code":10042,"message":"Please enable R2…"})
    GitHub Releases → الريبو عام، فأي ملف بيتحط فيه بيبقى مرئي للكل — مرفوض للأرشيف
"""
import argparse
import os
import sys
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN_DEFAULT = os.path.expanduser('~/.gce/hf_token')


def token(path=None):
    t = os.environ.get('HF_TOKEN') or os.environ.get('HUGGING_FACE_HUB_TOKEN')
    if t:
        return t.strip()
    p = os.path.abspath(path or TOKEN_DEFAULT)
    if p.startswith(REPO_ROOT + os.sep):
        print('التوكن جوه الريبو (%s) — ممنوع.' % p, file=sys.stderr); raise SystemExit(2)
    if not os.path.exists(p):
        print('مفيش توكن: %s (أو HF_TOKEN)' % p, file=sys.stderr); raise SystemExit(2)
    with open(p, encoding='utf-8') as f:
        return f.read().strip()


def api(tok):
    from huggingface_hub import HfApi
    return HfApi(token=tok)


def put(path, repo, name, repo_type='dataset', tok_path=None):
    t0 = time.time()
    a = api(token(tok_path))
    url = a.upload_file(path_or_fileobj=path, path_in_repo=name, repo_id=repo,
                        repo_type=repo_type)
    return {'ok': True, 'url': url, 'bytes': os.path.getsize(path),
            'seconds': round(time.time() - t0, 1)}


def get(name, repo, out_dir, repo_type='dataset', tok_path=None):
    from huggingface_hub import hf_hub_download
    t0 = time.time()
    p = hf_hub_download(repo_id=repo, filename=name, repo_type=repo_type,
                        token=token(tok_path), local_dir=out_dir)
    return {'ok': True, 'path': p, 'bytes': os.path.getsize(p),
            'seconds': round(time.time() - t0, 1)}


def ls(repo, repo_type='dataset', tok_path=None):
    a = api(token(tok_path))
    files = a.list_repo_files(repo_id=repo, repo_type=repo_type)
    return {'ok': True, 'count': len(files), 'files': files[:50]}


LIGHTNING_BASE = os.environ.get('LIGHTNING_STORAGE', '/home/zeus/storage')


def lightning_put(host, path, name):
    """هدف تاني للتخزين: ديسك ستوديو Lightning المجاني، عبر SSH."""
    import lightning_run as LR
    dest = LIGHTNING_BASE + '/' + os.path.dirname(name).strip('/')
    t0 = time.time()
    mk = LR.remote(host, 'mkdir -p %s' % dest)
    if mk['rc'] != 0:
        return {'ok': False, 'target': 'lightning', 'err': mk['out'] + mk['err']}
    import subprocess
    with open(path, 'rb') as f:
        r = subprocess.run(LR.ssh_base(host) + ['cat > %s/%s' % (LIGHTNING_BASE, name)],
                           stdin=f, capture_output=True, timeout=1800)
    return {'ok': r.returncode == 0, 'target': 'lightning', 'at': LIGHTNING_BASE + '/' + name,
            'bytes': os.path.getsize(path), 'seconds': round(time.time() - t0, 1),
            'err': (r.stderr or b'')[:200].decode('utf8', 'replace')}


def lightning_get(host, name, out_dir):
    import lightning_run as LR
    import subprocess
    t0 = time.time()
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, os.path.basename(name))
    with open(dst, 'wb') as f:
        r = subprocess.run(LR.ssh_base(host) + ['cat %s/%s' % (LIGHTNING_BASE, name)],
                           stdout=f, timeout=1800)
    return {'ok': r.returncode == 0 and os.path.getsize(dst) > 0, 'target': 'lightning',
            'path': dst, 'bytes': os.path.getsize(dst) if os.path.exists(dst) else 0,
            'seconds': round(time.time() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', default=os.environ.get('GCE_HF_REPO', ''))
    ap.add_argument('--put', default=None)
    ap.add_argument('--get', default=None)
    ap.add_argument('--ls', action='store_true')
    ap.add_argument('--name', default=None)
    ap.add_argument('--out', default='/tmp')
    ap.add_argument('--type', default='dataset', choices=['dataset', 'model'])
    ap.add_argument('--token-file', default=None)
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--target', default='hf', choices=['hf', 'lightning', 'both'],
                    help='hf (مستودع خاص) · lightning (ديسك الستوديو عبر SSH) · both (نسختين)')
    ap.add_argument('--ssh', default=os.environ.get('LIGHTNING_SSH', ''))
    a = ap.parse_args()

    if a.check:
        t = token(a.token_file)
        from huggingface_hub import HfApi
        who = HfApi(token=t).whoami()
        print({'ok': True, 'user': who.get('name'), 'token': 'شغال'})
        return 0
    if a.target == 'both':
        if not (a.ssh and a.repo):
            print('هدف both محتاج --repo و --ssh مع بعض')
            return 2
        if not a.put:
            print('هدف both للكتابة بس (--put)')
            return 2
        name = a.name or os.path.basename(a.put)
        r1 = put(a.put, a.repo, name, 'dataset', a.token_file)
        r2 = lightning_put(a.ssh, a.put, name)
        ok = bool(r1.get('ok')) and bool(r2.get('ok'))
        print({'ok': ok, 'name': name,
               'hf': {'ok': r1.get('ok'), 'seconds': r1.get('seconds')},
               'lightning': {'ok': r2.get('ok'), 'seconds': r2.get('seconds')}})
        return 0 if ok else 1
    if a.target == 'lightning':
        if not a.ssh:
            print('محتاج --ssh أو LIGHTNING_SSH لهدف lightning')
            return 2
        if a.put:
            r = lightning_put(a.ssh, a.put, a.name or os.path.basename(a.put))
        elif a.get:
            r = lightning_get(a.ssh, a.get, a.out)
        else:
            print('هدف lightning: --put أو --get بس')
            return 2
        print(r)
        return 0 if r.get('ok') else 1
    if not a.repo:
        print('محتاج --repo (أو GCE_HF_REPO)')
        return 2
    if a.put:
        name = a.name or os.path.basename(a.put)
        r = put(a.put, a.repo, name, a.type, a.token_file)
    elif a.get:
        r = get(a.get, a.repo, a.out, a.type, a.token_file)
    elif a.ls:
        r = ls(a.repo, a.type, a.token_file)
    else:
        print('محتاج --put أو --get أو --ls')
        return 2
    print(r)
    return 0 if r.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
