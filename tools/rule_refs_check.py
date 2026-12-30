#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""القواعد اللي بتسمّي أداة مش موجودة — تتقال، مش تتساب.

`RULES.md` بقى فيه قواعد جاية من خط الإنتاج، وبعضها بيسمّي أدوات (`add_audio.py` ·
`check_audio.py` · `render_short.py`) موجودة عندهم ومش موجودة هنا. القاعدة اللي
بتشاور على أداة مش في الريبو بتتقري كأنها متطبقة، وهي مش متطبقة — نفس عيلة «بوابة
من غير بيانات» (RULES 60).

    python3 tools/rule_refs_check.py
    python3 tools/rule_refs_check.py --doc RULES.md --allow tools/rule_refs_allow.txt

الاستثناءات في `tools/rule_refs_allow.txt`، سطر لكل أداة: `name  # السبب`.
والاستثناء اللي مابقاش ليه لزوم (الأداة اتضافت، أو الإشارة اتشالت) **بيفشّل
الفحص** — الاستثناء اللي بيفضل للأبد بيبقى هو نفسه بوابة مفتوحة.

كود الخروج: ٠ كل أداة مذكورة موجودة أو مستثناة بسبب · ٣ ناقصة أو استثناء بايت ·
٢ استخدام غلط.
"""
import argparse
import os
import re
import sys

DIRS = ('tools', 'gates', 'orchestrator/src', 'orchestrator/test', 'pipeline', 'queue', '.')
DATA_EXT = ('.csv', '.json', '.txt')
TOOL_RE = re.compile(r'(?<![\w/`])([A-Za-z][A-Za-z0-9_]+\.(?:py|mjs|sh))(?![\w])')
TICK_RE = re.compile(r'`([A-Za-z0-9_]+\.(?:py|mjs|sh))`')


def existing(root):
    have = set()
    for d in DIRS:
        p = os.path.join(root, d)
        if not os.path.isdir(p):
            continue
        for n in os.listdir(p):
            if os.path.isfile(os.path.join(p, n)):
                have.add(n)
    return have


def refs(path):
    txt = open(path, encoding='utf-8').read()
    return sorted(set(TOOL_RE.findall(txt)) | set(TICK_RE.findall(txt)))


def allow(path):
    out = {}
    if not os.path.isfile(path):
        return out
    for line in open(path, encoding='utf-8'):
        line = line.split('#', 1)
        name = line[0].strip()
        why = (line[1].strip() if len(line) > 1 else '')
        if name:
            out[name] = why
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--doc', default='RULES.md')
    ap.add_argument('--allow', default='tools/rule_refs_allow.txt')
    ap.add_argument('--root', default='.')
    a = ap.parse_args()

    if not os.path.isfile(a.doc):
        print('REFUSED: مفيش مستند: %s — الفحص مابيعدّيش على مدخل ناقص' % a.doc)
        return 3

    have = existing(a.root)
    named = refs(a.doc)
    if not named:
        print('REFUSED: %s مش بيسّمّي ولا أداة — الفحص مش قادر يقيس' % a.doc)
        return 3
    allowed = allow(a.allow)

    missing = [n for n in named if n not in have and n not in allowed]
    stale = [n for n in allowed if n not in named or n in have]

    for n in sorted(allowed):
        if n in named and n not in have:
            print('مستثنى: %-28s %s' % (n, allowed[n] or '(من غير سبب مكتوب)'))
    if missing:
        print('REFUSED: %d أداة مذكورة ومش موجودة ومش مستثناة: %s'
              % (len(missing), ' · '.join(missing)))
    if stale:
        print('REFUSED: %d استثناء مابقاش ليه لزوم (الأداة اتضافت أو الإشارة اتشالت): %s'
              % (len(stale), ' · '.join(sorted(stale))))
    if missing or stale:
        return 3

    print('OK %d إشارة أدوات · %d موجودة · %d مستثناة بسبب (%s)'
          % (len(named), len(named) - len(allowed), len(allowed), a.doc))
    return 0


if __name__ == '__main__':
    sys.exit(main())
