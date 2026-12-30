#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""هوية الكوميت: عنوان noreply بتاع GitHub، مش إيميل حد.

main، 30 ديسمبر: عنوان إيميل شخصي كان مكتوب في رسايل كوميتات قديمة في ريبو عام. التاريخ مااتلمسش (إعادة كتابته بتكسر كل SHA في التقارير)، بس من دلوقتي كل
كوميت بيوقّع بـ`<id>+<user>@users.noreply.github.com` — العنوان اللي GitHub بيولّده
للحساب، ومابيوصّلش لأي إيميل.

    python3 tools/git_identity.py            # يطبع: الاسم والعنوان
    python3 tools/git_identity.py --apply    # يظبط git config في الريبو الحالي
    python3 tools/git_identity.py --check    # يتأكد إن الإعداد الحالي هو ده (كود ٣ لو لأ)

المكان الوحيد للهوية: أي خطوة بتكتب كوميت بتنادي `--apply` الأول، ومحدش بيكتب
العنوان بإيده في ووركفلو.
"""
import argparse
import os
import subprocess
import sys

NAME = 'gce-bot'
EMAIL = '372058054+germancarsegypt@users.noreply.github.com'
NOREPLY = '@users.noreply.github.com'


def current(key):
    r = subprocess.run(['git', 'config', '--get', key], capture_output=True, text=True)
    return (r.stdout or '').strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()

    if a.apply:
        for k, v in (('user.name', NAME), ('user.email', EMAIL)):
            r = subprocess.run(['git', 'config', k, v], capture_output=True, text=True)
            if r.returncode != 0:
                print('REFUSED: git config %s فشل: %s' % (k, (r.stderr or '').strip()[:160]))
                return 3
        print('OK identity %s <%s>' % (NAME, EMAIL))
        return 0

    if a.check:
        got = (current('user.name'), current('user.email'))
        if got != (NAME, EMAIL):
            print('REFUSED: هوية الكوميت غلط: %s <%s> — المطلوب %s <%s>'
                  % (got[0] or '-', got[1] or '-', NAME, EMAIL))
            return 3
        print('OK identity %s <%s>' % got)
        return 0

    print('%s <%s>' % (NAME, EMAIL))
    return 0


if __name__ == '__main__':
    sys.exit(main())
