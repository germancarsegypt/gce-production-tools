# -*- coding: utf-8 -*-
"""اسم واحد لوافات الـVO: ep<رقم الحلقة>_l<رقم السطر>.wav

كل الأدوات (render_v6 · add_audio · cut_line · revoice · stt_ep) بتستخدم الاسم ده.
الاسم القديم <NN>.wav مقبول للقراءة بس، ومش بيتكتب تاني.
"""
import os
import re


def num_of(ep):
    return "".join(c for c in os.path.basename(str(ep).rstrip("/")) if c.isdigit())


def name(ep, line):
    return "ep%s_l%02d.wav" % (num_of(ep), int(line))


def find(vodir, ep, line):
    for c in (name(ep, line), "%02d.wav" % int(line), "line_%03d.wav" % int(line)):
        p = os.path.join(vodir, c)
        if os.path.exists(p):
            return p
    return None


def items(vodir, ep):
    """[(رقم السطر, المسار)] — بيقبل الاسم الموحّد والقديم."""
    out = []
    if not os.path.isdir(vodir):
        return out
    for f in os.listdir(vodir):
        if not f.endswith(".wav"):
            continue
        m = re.search(r"_l(\d+)\.wav$", f) or re.match(r"^(\d+)\.wav$", f)
        if m:
            out.append((int(m.group(1)), os.path.join(vodir, f)))
    return sorted(out)
