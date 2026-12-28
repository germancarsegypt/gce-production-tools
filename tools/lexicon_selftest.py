"""سكربتات المعجم تشتغل على أي جهاز — مش بس على الجهاز اللي فيه /downloads.

٣ سكربتات (build2 · master · wrong) كان فيهم `D='/downloads/'` مكتوب بالإيد،
و`build_master.py` كان بيقع تبعًا لأن `master` بيرمي وهو بيتعمله import.
على Lightning (مالوش /downloads) الأربعة كانوا بيقعوا بـFileNotFoundError،
والخطأ كان بيتقري كأنه «عطل مجهول» — وهو مسار ثابت في سطر واحد.

الاختبار ده بيسأل ٣ حاجات:
  أ) كل سكربت في lexicon/ بيخلص بكود ٠ وcwd برّه المجلد (مسار ثابت يبان فورًا).
  ب) لو ملف البيانات ناقص، الوقفة بكود ٢ ورسالة — مش traceback.
  ج) مفيش مسار بيانات مكتوب بالإيد في أي سكربت (المسار في paths.py وبس).

    python3 tools/lexicon_selftest.py
    python3 tools/lexicon_selftest.py --json

كود الخروج 0 = كله تمام. 3 = فيه سكربت لسه بيتوقع مكان معيّن.
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PY_ = sys.executable
BAD_LITERAL = '/downloads'


def _env(lexdir):
    e = dict(os.environ)
    e['GCE_DATA'] = os.path.join(lexdir, 'fixed')
    e['PYTHONPATH'] = lexdir + (os.pathsep + e['PYTHONPATH'] if e.get('PYTHONPATH') else '')
    return e


def _copy_lexicon(lexdir, dest):
    """نسخة من المعجم في مكان تاني — عشان الاختبار مايكتبش في الريبو.

    المعجم بيكتب مخرجاته جوه مجلده (terms_master.csv · tashkeel.csv …)، فتشغيله
    في مكانه بيسيب أثر في git. النسخة دي بتثبت كمان إن المجلد كله بيتنقل.
    """
    import shutil
    os.makedirs(dest, exist_ok=True)
    for name in os.listdir(lexdir):
        src = os.path.join(lexdir, name)
        if name == '__pycache__' or name.startswith('.'):
            continue
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dest, name), dirs_exist_ok=True)
        elif name.endswith(('.py', '.csv', '.json', '.txt')):
            shutil.copy2(src, os.path.join(dest, name))
    return dest


def check_scripts(lexdir, work):
    """أ) كل سكربت بيخلص بكود ٠ من برّه المجلد، ومن نسخة في مكان تاني."""
    rows = []
    run_dir = os.path.join(work, 'run')
    os.makedirs(run_dir, exist_ok=True)
    lex = _copy_lexicon(lexdir, os.path.join(work, 'lex'))
    scripts = sorted(p for p in glob.glob(os.path.join(lex, '*.py'))
                     if os.path.basename(p) != 'paths.py')
    for p in scripts:
        try:
            r = subprocess.run([PY_, p], capture_output=True, text=True,
                               cwd=run_dir, env=_env(lex), timeout=180)
            rc, tail = r.returncode, ((r.stdout or '') + (r.stderr or '')).strip().splitlines()[-2:]
        except subprocess.TimeoutExpired:
            rc, tail = -1, ['timeout']
        if rc != 0:
            rows.append({'name': os.path.basename(p), 'rc': rc, 'tail': tail})
    return rows, len(scripts)


def check_missing_file(lexdir, work):
    """ب) ملف ناقص = كود ٢ ورسالة واضحة، مش traceback."""
    code = ('import sys, paths\n'
            "paths.data_dirs = lambda: ['%s']\n"
            "paths.need('__nope__.txt')\n" % os.path.join(work, 'empty'))
    os.makedirs(os.path.join(work, 'empty'), exist_ok=True)
    r = subprocess.run([PY_, '-c', code], capture_output=True, text=True,
                       cwd=work, env=_env(os.path.join(work, 'lex')), timeout=60)
    out = (r.stdout or '') + (r.stderr or '')
    return {'rc': r.returncode,
            'clean': r.returncode == 2 and 'Traceback' not in out and '__nope__' in out,
            'tail': out.strip().splitlines()[-3:]}


def check_no_literal(lexdir):
    """ج) مفيش مسار بيانات مكتوب بالإيد برّه paths.py."""
    hits = []
    for p in sorted(glob.glob(os.path.join(lexdir, '*.py'))):
        if os.path.basename(p) == 'paths.py':
            continue
        txt = open(p, encoding='utf-8', errors='replace').read()
        for i, line in enumerate(txt.splitlines(), 1):
            if BAD_LITERAL in line and not line.lstrip().startswith('#'):
                hits.append('%s:%d' % (os.path.basename(p), i))
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lexicon', default=os.path.join(REPO, 'lexicon'))
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    if not os.path.isdir(a.lexicon):
        sys.stderr.write('مجلد المعجم مش موجود: %s\n' % a.lexicon)
        return 2
    work = tempfile.mkdtemp(prefix='lexsel_')
    crashed, total = check_scripts(a.lexicon, work)
    missing = check_missing_file(a.lexicon, work)
    literal = check_no_literal(a.lexicon)

    bad = bool(crashed) or not missing['clean'] or bool(literal)
    if a.json:
        print(json.dumps({'scripts': total, 'crashed': crashed, 'missing_file': missing,
                          'hardcoded': literal, 'failed': bad}, ensure_ascii=False, indent=1))
    else:
        print('  سكربتات اتشغلت: %d · وقعوا: %d' % (total, len(crashed)))
        for c in crashed:
            print('    ✗ %-24s rc=%s %s' % (c['name'], c['rc'], ' / '.join(c['tail'])[-160:]))
        print('  ملف ناقص → كود %d · رسالة نضيفة: %s' % (missing['rc'], 'أيوه' if missing['clean'] else 'لأ'))
        if not missing['clean']:
            print('    ' + ' / '.join(missing['tail']))
        print('  مسار مكتوب بالإيد: %d' % len(literal))
        for h in literal:
            print('    ✗ ' + h)
        print('النتيجة: %s' % ('المعجم بيشتغل على أي جهاز' if not bad
                              else 'لسه فيه سكربت بيتوقع مكان معيّن'))
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
