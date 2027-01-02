#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rc=1 مش رفض: فحص ستاتيكي بيمشي على أي ريبو، بلا اعتماديات.

**المشكلة اللي بيقفلها:** `sys.exit('رسالة')` و`raise SystemExit('رسالة')` و
`sys.exit(1)` كلهم بيخرجوا بكود **١** — نفس كود الاستثناء غير المتعالج. يعني
بوابة **وقعت** وبوابة **رفضت** بيتقروا نفس الحاجة في أي سجل، واللي بيقرا بيفتكر
إن الفحص منع حاجة وهو ما اشتغلش أصلًا. وده أسوأ من بوابة مش موجودة.

**القاعدة (RULES 42):** رفض على مدخل ناقص = **٢** · رفض بوابة = **٣/٤** ·
`1` = وقعة بس.

    python3 tools/exit_code_audit.py --dir tools
    python3 tools/exit_code_audit.py --dir tools --json out.json

كود الخروج: ٠ نضيف · ٣ فيه ملاحظات · ٢ استخدام غلط.
"""
import argparse
import ast
import io
import json
import os
import re
import sys


def _string_lines(src):
    """أرقام السطور اللي جوه سترينج — الفحص مايشوفش الرسائل نفسها كأنها كود."""
    import tokenize
    out = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            # السترينج اللي على أكتر من سطر بس (docstring). سطر فيه نص عادي
            # زي sys.exit('رسالة') هو بالظبط اللي بندوّر عليه — مايتشالش.
            if tok.type == tokenize.STRING and tok.start[0] != tok.end[0]:
                for n in range(tok.start[0], tok.end[0] + 1):
                    out.add(n)
    except Exception:  # noqa: BLE001
        return set()
    return out


def _files(d):
    for name in sorted(os.listdir(d)):
        if name.endswith('.py'):
            yield os.path.join(d, name)


def audit_file(path):
    """(findings[]) — كل ملاحظة فيها الملف والسطر وإيه المشكلة بالظبط."""
    out = []
    try:
        src = io.open(path, encoding='utf-8').read()
    except Exception as e:  # noqa: BLE001
        return [{'file': path, 'line': 0, 'kind': 'unreadable', 'msg': 'مش مقروء: %s' % e}]
    lines = src.split('\n')
    skip = _string_lines(src)

    # ١) بيستخدم sys من غير ما يستورده = وقعة مؤكدة أول ما يتنفّذ
    uses_sys = re.search(r'\bsys\.', src)
    imports_sys = re.search(r'^\s*(import sys\b|import .*\bsys\b|from sys import)', src, re.M)
    if uses_sys and not imports_sys:
        ln = next((i for i, l in enumerate(lines, 1) if re.search(r'\bsys\.', l)), 0)
        out.append({'file': path, 'line': ln, 'kind': 'missing_import_sys',
                    'msg': 'بتستخدم sys من غير import sys — هتقع بـNameError'})

    # ٢) رفض بكود ١: رسالة في sys.exit/SystemExit، أو ١ صريحة
    for i, l in enumerate(lines, 1):
        if i in skip:  # جوه سترينج (docstring أو رسالة) — مش كود
            continue
        code = l.split('#', 1)[0]
        if re.search(r'\bsys\.exit\(\s*[\'"f]', code) or re.search(r'SystemExit\(\s*[\'"f]', code):
            out.append({'file': path, 'line': i, 'kind': 'refusal_exit_1',
                        'msg': "رفض برسالة = كود ١ = شكله زي الوقعة؛ اطبع الرسالة واخرج بـ٢"})
        elif re.search(r'\bsys\.exit\(\s*1\s*\)|SystemExit\(\s*1\s*\)', code):
            out.append({'file': path, 'line': i, 'kind': 'explicit_exit_1',
                        'msg': 'خروج صريح بكود ١ — مش ممكن يتفرّق عن الوقعة'})

    # ٣) main() من غير sys.exit = بتخرج ٠ دايمًا (RULES 36)
    try:
        tree = ast.parse(src)
    except SyntaxError:
        tree = None
    if tree is not None:
        calls_main = any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and getattr(n.func.value, 'id', '') == 'sys' and n.func.attr == 'exit'
            for n in ast.walk(tree))
        has_main = any(isinstance(n, ast.FunctionDef) and n.name == 'main' for n in ast.walk(tree))
        if has_main and not calls_main:
            out.append({'file': path, 'line': 0, 'kind': 'main_without_exit',
                        'msg': 'فيها main() ومفيش sys.exit — كود الخروج مش بيرجع'})
    return out


def main():
    ap = argparse.ArgumentParser(description='فحص أكواد الخروج: 1 = وقعة، مش رفض')
    ap.add_argument('--dir', required=True, help='مجلد الأدوات')
    ap.add_argument('--json', default='', help='اكتب التقرير هنا')
    a = ap.parse_args()
    if not os.path.isdir(a.dir):
        print('مفيش مجلد: %s' % a.dir, file=sys.stderr)
        return 2
    findings = []
    n_files = 0
    # ٠) الاتفاق نفسه لازم يكون مكتوب — جدول في الرأس بس بيتنسى.
    # بس لو إحنا في شجرة فيها docs/ — الشجرة المؤقتة في الاختبارات مالهاش docs،
    # ولو فشلناها هناك الفحص بيبلع الاختبار السلبي بدل ما يمسك البايظ.
    docs_dir = os.path.join(os.path.dirname(os.path.abspath(a.dir)), 'docs')
    if os.path.isdir(docs_dir):
        doc = os.path.join(docs_dir, 'EXIT_CODES.md')
        try:
            dtext = io.open(doc, encoding='utf-8').read()
        except OSError:
            dtext = ''
        missing = [c for c in ('٠', '١', '٢', '٣', '٤') if c not in dtext]
        if missing:
            findings.append({'file': doc, 'line': 0, 'kind': 'exit_codes_doc',
                             'msg': 'اتفاق أكواد الخروج مش مكتوب في docs/EXIT_CODES.md — ناقص: %s'
                                    % ' '.join(missing)})
    for p in _files(a.dir):
        n_files += 1
        findings += audit_file(p)
    kinds = {}
    for f in findings:
        kinds[f['kind']] = kinds.get(f['kind'], 0) + 1
    if a.json:
        with io.open(a.json, 'w', encoding='utf-8') as fh:
            json.dump({'files': n_files, 'findings': findings, 'counts': kinds},
                      fh, ensure_ascii=False, indent=1)
    if not findings:
        print('نضيف: %d ملف · مفيش رفض بكود ١ ومفيش sys بلا import' % n_files, flush=True)
        return 0
    print('GATE: %d ملاحظة في %d ملف' % (len(findings), n_files), flush=True)
    for f in findings[:40]:
        print('  %s:%d  %s' % (os.path.basename(f['file']), f['line'], f['msg']), flush=True)
    if len(findings) > 40:
        print('  … و%d كمان' % (len(findings) - 40), flush=True)
    return 3


if __name__ == '__main__':
    sys.exit(main())
