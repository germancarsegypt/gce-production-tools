#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""خطوة دفع على `main`: rebase قبلها، ومفيش `continue-on-error` عليها.

**ليه:** `maestro-cycle.yml` كان بيكتب `docs/NEXT.md` ويدفع كل ٣٠ دقيقة، والخطوة
عليها `continue-on-error: true`. يعني لو الدفع اتصادم مع دفع تاني، الـrun يفضل
**أخضر** والملف يسكت من غير ما حد يعرف — واللي بيقرا `NEXT.md` بيثق فيه.
«نتيجة بتترمي» في خطوة كتابة مش في فحص، بس العيلة واحدة.

**القاعدة (RULES #66):** أي ووركفلو بيدفع لازم يعمل `pull --rebase` قبل الدفع، وأي
خطوة دفع ممنوع يكون عليها `continue-on-error`. الاتنين مع بعض: الـrebase بيمنع
التصادم اللي مش لازم يحصل، وشيل `continue-on-error` بيضمن إن اللي يحصل يبان.

**القاعدة عن السلوك مش عن الهوية:** مين بيدفع بيتغير (توكن · GITHUB_TOKEN · بوت)،
والسلوك هو اللي بيكسر.

الرسالة بتقول الملف والخطوة والناقص إيه.

كود الخروج: ٠ كل خطوات الدفع سليمة · ٣ فيه خطوة ناقصة · ٢ مش قادر أقرا الووركفلوز.
"""
import argparse
import os
import re
import sys

STEP = re.compile(r'^(\s*)- ')


def steps(text):
    """(اسم الخطوة, نص الخطوة) — تقسيم بالمسافة البادئة لبدايات الخطوات."""
    lines = text.splitlines()
    starts = [(i, len(m.group(1))) for i, l in enumerate(lines)
              if (m := STEP.match(l)) and re.match(r'^\s*- (name|uses|run|if|env|with):', l)]
    if not starts:
        return []
    indent = min(ind for _, ind in starts)
    bounds = [i for i, ind in starts if ind == indent]
    out = []
    for n, i in enumerate(bounds):
        end = bounds[n + 1] if n + 1 < len(bounds) else len(lines)
        block = lines[i:end]
        name = ''
        m = re.search(r'-\s+name:\s*(.+)', block[0])
        if m:
            name = m.group(1).strip().strip('"\'')
        else:
            m = re.search(r'-\s+(uses|run):\s*(.+)', block[0])
            if m:
                name = '(%s) %s' % (m.group(1), m.group(2).strip())
        out.append((name or '(بلا اسم)', '\n'.join(block)))
    return out


def check_file(path):
    bad = []
    text = open(path, encoding='utf-8').read()
    for name, block in steps(text):
        if 'git push' not in block:
            continue
        why = []
        if re.search(r'continue-on-error:\s*true', block):
            why.append('continue-on-error: true — دفعة فاشلة والـrun أخضر')
        if 'pull --rebase' not in block and 'pull -r' not in block:
            why.append('مفيش git pull --rebase قبل الدفع')
        if why:
            bad.append((os.path.basename(path), name, why))
    return bad


def main():
    ap = argparse.ArgumentParser(description='خطوات الدفع في الووركفلوز')
    ap.add_argument('--dir', default=os.path.join(os.getcwd(), '.github', 'workflows'))
    a = ap.parse_args()
    if not os.path.isdir(a.dir):
        print('MISSING_INPUT: مفيش %s — مش قادر أفحص' % a.dir, file=sys.stderr)
        return 2
    files = sorted(f for f in os.listdir(a.dir) if f.endswith(('.yml', '.yaml')))
    if not files:
        print('MISSING_INPUT: مفيش ووركفلوز في %s' % a.dir, file=sys.stderr)
        return 2
    bad, pushes = [], 0
    for f in files:
        p = os.path.join(a.dir, f)
        for _, block in steps(open(p, encoding='utf-8').read()):
            if 'git push' in block:
                pushes += 1
        bad += check_file(p)
    if bad:
        for f, name, why in bad:
            print('FAIL %s  ·  خطوة «%s»' % (f, name))
            for w in why:
                print('     - %s' % w)
        print('%d خطوة دفع ناقصة من %d' % (len(bad), pushes))
        return 3
    print('OK — %d خطوة دفع، كلها rebase قبل الدفع ومفيش continue-on-error (%d ووركفلو)'
          % (pushes, len(files)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
