#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""النسخة الاحتياطية اللي محدش جرّب يرجّعها مش نسخة احتياطية.

**ليه:** النسخة الاحتياطية بتتحكم بحاجة واحدة — إنك تقدر تعمل استرجاع منها
النهاردة. `git bundle verify` و`fsck` على الجهاز اللي عمل النسخة مابيثبتوش إن
النسخة اللي على الريموت سليمة: البايتات اللي على GitHub هي اللي بتفرق، مش اللي
على جهازك.

**اللي بيعمله:** استرجاع حقيقي — كلون من الريموت (أو من مجلد موجود) في مكان نضيف،
`git fsck --full` جوّه الكلون، وعدّ الكوميتات والملفات. لو الأرقام مش زي المتوقع،
النتيجة **رفض** ومابتقولش «تمام».

    backup_restore_check.py --remote https://…/gce-production-private.git \\
        --expect-commits 96 --expect-files 1563
    backup_restore_check.py --dir /tmp/mirror --expect-commits 96 --expect-files 1563

كود الخروج: ٠ استرجاع سليم والأرقام مطابقة · ٣ تالف أو الأرقام مختلفة · ٢ مش قادر
أشتغل (مفيش مصدر · مفيش git).
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile


def git(args, cwd, timeout=600):
    return subprocess.run(['git'] + args, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def main():
    ap = argparse.ArgumentParser(description='استرجاع حقيقي من نسخة احتياطية')
    ap.add_argument('--remote', default='', help='رابط الريموت — بيتعمل كلون نضيف')
    ap.add_argument('--dir', default='', help='كلون موجود (مش بيتعمل كلون جديد)')
    ap.add_argument('--expect-commits', type=int, default=-1)
    ap.add_argument('--expect-files', type=int, default=-1)
    ap.add_argument('--keep', action='store_true', help='سيب الكلون المؤقت للمراجعة')
    a = ap.parse_args()
    if not (a.remote or a.dir):
        print('MISSING_INPUT: مفيش --remote ولا --dir — مفيش حاجة أرجّع منها', file=sys.stderr)
        return 2
    if not shutil.which('git'):
        print('MISSING_INPUT: مفيش git — مش قادر أعمل استرجاع', file=sys.stderr)
        return 2

    tmp = None
    path = a.dir
    if a.remote:
        tmp = tempfile.mkdtemp(prefix='restore_')
        path = os.path.join(tmp, 'clone')
        r = git(['clone', '--quiet', a.remote, path], cwd=tmp)
        if r.returncode != 0:
            print('REFUSED: الكلون فشل من %s — %s' % (a.remote, (r.stderr or '').strip()[:300]))
            if tmp and not a.keep:
                shutil.rmtree(tmp, ignore_errors=True)
            return 3
    # كلون عادي (.git جوّاه) أو كلون --mirror (bare: HEAD و objects في الجذر)
    if not (os.path.isdir(os.path.join(path, '.git'))
            or (os.path.isfile(os.path.join(path, 'HEAD'))
                and os.path.isdir(os.path.join(path, 'objects')))):
        print('REFUSED: %s مش كلون git' % path)
        return 3

    fsck = git(['fsck', '--full'], cwd=path)
    bad = [l for l in (fsck.stdout or '').splitlines()
           if l and not l.startswith(('dangling', 'notice:'))]
    if fsck.returncode != 0 or bad:
        print('REFUSED: fsck لقى مشاكل في %s' % path)
        for l in (bad or (fsck.stderr or '').splitlines())[:10]:
            print('   ' + l)
        return 3

    rc = git(['rev-list', '--count', 'HEAD'], cwd=path)
    commits = int((rc.stdout or '0').strip() or 0) if rc.returncode == 0 else -1
    # ls-tree مش ls-files: الكلون --mirror مفيش فيه worktree ولا index، فـls-files
    # بيرجّع صفر ملف على نسخة سليمة — «صفر» كان هيبقى رفض كاذب.
    rf = git(['ls-tree', '-r', '--name-only', 'HEAD'], cwd=path)
    files = len((rf.stdout or '').splitlines())
    head = git(['rev-parse', '--short', 'HEAD'], cwd=path).stdout.strip()

    problems = []
    if a.expect_commits >= 0 and commits != a.expect_commits:
        problems.append('الكوميتات %d والمتوقع %d' % (commits, a.expect_commits))
    if a.expect_files >= 0 and files != a.expect_files:
        problems.append('الملفات %d والمتوقع %d' % (files, a.expect_files))
    if commits <= 0:
        problems.append('مفيش كوميتات — الاسترجاع طلع فاضي')
    if problems:
        print('REFUSED: الاسترجاع مش مطابق (%s) · HEAD %s' % (' · '.join(problems), head))
        return 3

    print('OK استرجاع: %d كوميت · %d ملف · HEAD %s · fsck نضيف · %s'
          % (commits, files, head, path))
    if tmp and not a.keep:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
