# -*- coding: utf-8 -*-
"""قراءة سطور المصادر — التعليقات مش سند.

أي ملف sources.txt كل سطوره مبدوءة بـ# هو ملف فاضي من السند، حتى لو حجمه كبير.
أي بوابة بتقرا الملف كله نص لازم تمر من هنا.
"""


def source_lines(path):
    if not path or not __import__("os").path.exists(path):
        return []
    out = []
    for ln in open(path, encoding="utf-8"):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        out.append(s)
    return out


def source_text(path):
    return " ".join(" ".join(source_lines(path)).split())


def find_asset(ep, filename):
    """مكان الملف المشتق للحلقة — جوّه مجلد الحلقة الأول، وبعدين شجرة fline/ وqueue_v6.

    البوابات كانت بتقرا `fline/assets/<ep>/` بس، والمسار ده مش موجود في نسخة نضيفة
    من الريبو — يعني البوابة موجودة كملف ومش موجودة كبوابة. الترتيب هنا بيوسّع
    **مكان البحث** مش **الشرط**: نفس الملف، نفس الفحص.
    """
    import os as _os
    ep = (ep or "").rstrip("/")
    name = _os.path.basename(ep)
    repo = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    for c in (_os.path.join(ep, filename),
              _os.path.join(repo, "fline", "assets", name, filename),
              _os.path.join(repo, "fline", name, filename),
              _os.path.join(repo, "queue_v6", name, filename)):
        if _os.path.exists(c):
            return c
    return None
