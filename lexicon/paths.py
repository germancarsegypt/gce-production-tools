# -*- coding: utf-8 -*-
"""مكان ملفات البيانات — مكان واحد، ومش مكتوب في الكود.

كان `D='/downloads/'` مكتوب بالإيد في ٣ سكربتات (build2 · master · wrong).
النتيجة: على أي جهاز مالوش /downloads (Lightning مثلًا) السكربت بيقع
بـFileNotFoundError، والخطأ بيتقري كأنه «عطل مجهول على Lightning» — وهو مجرد
مسار ثابت في سطر واحد.

الترتيب: $GCE_DATA ← lexicon/fixed (جوه الريبو) ← /downloads ← ~/downloads.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def data_dirs():
    """الأماكن اللي بندوّر فيها، بالترتيب، من غير تكرار."""
    cand = [os.environ.get('GCE_DATA'),
            os.path.join(HERE, 'fixed'),
            '/downloads',
            os.path.join(os.path.expanduser('~'), 'downloads')]
    out = []
    for d in cand:
        if d and os.path.isdir(d) and d not in out:
            out.append(d)
    return out


def find(name):
    """أول مكان فيه الملف، أو None لو مش موجود في أي مكان."""
    for d in data_dirs():
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None


def need(name):
    """مسار الملف، أو وقفة واضحة بكود ٢ — مش traceback."""
    p = find(name)
    if p:
        return p
    dirs = ' · '.join(data_dirs()) or '(مفيش مكان موجود)'
    sys.stderr.write('ملف البيانات مش موجود: %s\nدوّرت في: %s\n'
                     'حدّد GCE_DATA بالمكان الصح.\n' % (name, dirs))
    sys.exit(2)


def local(name):
    """ملف جوه مجلد المعجم — للقراءة والكتابة.

    المسار النسبي معناه «حسب إنت واقف فين»، وده نفس عيب `/downloads`: المكان
    مش مكتوب في البيانات، هو مكتوب في طريقة الاستدعاء. المعجم سلسلة (build_master
    بيكتب terms_master.csv وgaps.py بيقراه)، فلو الاتنين اتشغلوا من مكانين
    مختلفين السلسلة بتتكسر من غير ما حد ياخد باله.
    """
    return os.path.join(HERE, name)
