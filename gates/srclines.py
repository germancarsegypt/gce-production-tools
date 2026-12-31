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
