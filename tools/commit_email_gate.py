#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة: أي كوميت جديد لازم يوقّع بعنوان noreply بتاع GitHub.

main، 30 ديسمبر: ريبو عام فيه إيميل شخصي في رسايل كوميتين قديمين. التاريخ مااتلمسش،
بس البوابة دي بتمنع إن واحد تاني يتكتب — والمصدر اللي بيكتب بيتظبط من
`tools/git_identity.py`.

    commit_email_gate.py                       # آخر كوميت بس
    commit_email_gate.py --range BEFORE..HEAD  # كل الجديد في الدفعة
    commit_email_gate.py --rev <sha>

كود الخروج: ٠ كل الجديد نضيف · ٣ فيه كوميت بعنوان تاني · ٢ استخدام غلط.

`before` في أول دفعة لفرع جديد بييجي كله أصفار؛ في الحالة دي البوابة بتفحص آخر
كوميت بس وبتقول كده — مش بتعدّي بصمت على دفعة كاملة.
"""
import argparse
import subprocess
import sys

NOREPLY = '@users.noreply.github.com'
ZERO = '0' * 7


def git(args):
    r = subprocess.run(['git'] + args, capture_output=True, text=True)
    return r.returncode, (r.stdout or '').strip(), (r.stderr or '').strip()


def commits(rng, rev):
    if rev:
        return [rev], 'كوميت واحد (%s)' % rev[:7]
    if not rng:
        rc, out, err = git(['rev-parse', 'HEAD'])
        if rc != 0:
            return None, 'مفيش HEAD: ' + err[:120]
        return [out], 'آخر كوميت'
    before, _, head = rng.partition('..')
    head = head or 'HEAD'
    if not before or before.startswith(ZERO) or set(before) == {'0'}:
        rc, out, _ = git(['rev-parse', head])
        if rc != 0:
            return None, 'مرجع مش مقروء: ' + head
        return [out], 'دفعة أولى لفرع — آخر كوميت بس (%s)' % head[:7]
    rc, out, err = git(['rev-list', '%s..%s' % (before, head)])
    if rc != 0:
        return None, ('المدى مش مقروء (%s..%s): %s — لو الكلون سطحي، نزّل التاريخ '
                      'بـfetch-depth: 0؛ البوابة مابتعدّيش من غير ما تفحص'
                      % (before[:12], head, err[:120]))
    return ([x for x in out.splitlines() if x], '%d كوميت في الدفعة' % len(out.splitlines()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--range', default='')
    ap.add_argument('--rev', default='')
    a = ap.parse_args()

    shas, note = commits(a.range, a.rev)
    if shas is None:
        print('REFUSED: ' + note)
        return 2
    if not shas:
        print('OK مفيش كوميت جديد (%s)' % note)
        return 0

    bad = []
    for sha in shas:
        rc, out, _ = git(['log', '-1', '--format=%ae%x00%ce%x00%s', sha])
        if rc != 0:
            bad.append((sha, '?', '?', 'مش مقروء'))
            continue
        parts = out.split('\x00')
        ae = parts[0] if parts else ''
        ce = parts[1] if len(parts) > 1 else ''
        subj = parts[2] if len(parts) > 2 else ''
        for who, addr in (('المؤلف', ae), ('المودِع', ce)):
            if not addr.endswith(NOREPLY):
                bad.append((sha, who, addr, subj))

    if bad:
        print('REFUSED: %d كوميت بعنوان مش noreply (%s)' % (len({b[0] for b in bad}), note))
        for sha, who, addr, subj in bad[:10]:
            print('  %s %s: %s — %s' % (sha[:7], who, addr or '(فاضي)', subj[:60]))
        print('  الإصلاح: python3 tools/git_identity.py --apply قبل الكتابة، '
              'و`git commit --amend --reset-author` على الكوميت اللي لسه مادفعش.')
        return 3
    print('OK %s: كل الكوميتات بعنوان noreply (%d)' % (note, len(shas)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
