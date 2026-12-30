#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مفتاح فحص الصوت — قرار واحد في مكان واحد، وأثر مكتوب لما يتقفل.

**العيب اللي الملف ده بيقفله:** نفس الشرط (`فحص الصوت متخطّى`) كان مكتوب **تلات
مرات** بصيغ مختلفة: `render30.py` بيقرا المتغيّر **و** `--no-voice-qc`،
`lightning_run.py` بيقرا المتغيّر بس (فالعلم مش شغال عنده)، و`suite.py` بيعدّي
العلم من بره. بابين على نفس الشرط، واحد منهم أوسع من التاني — والفرق بينهم
مش قرار، هو نسخة قديمة من السطر.

**والتاني:** التعليق في `render30.py` كان بيقول «وبيتكتب في السجل إنه اتشال».
ما كانش بيتكتب في أي سجل — كان بيتطبع على الشاشة، والشاشة بتضيع مع الرن. الفحص
اللي بيتخطى من غير أثر بيبان زي الفحص اللي عدّى.

    from voice_qc_switch import decision, record_skip
    skip, why = decision(sys.argv)        # (False, '') أو (True, 'GCE_VOICE_QC=off')
    if skip:
        record_skip(out_dir, ep, why)     # ملف دائم: out/<ep>_wer_skipped.json

كود الخروج مش هنا — الملف دالة بس.
"""
import json
import os
import sys
import time

# نفس القيم المقبولة قبل التوحيد — مفيش توسيع ومفيش تضييق في نفس الكوميت.
OFF_VALUES = ('off', '0', 'no')
FLAG = '--no-voice-qc'
SUFFIX = '_wer_skipped.json'


def decision(argv=None, env=None):
    """(متخطّى؟, السبب). قيمة غريبة = **مش** متخطّى: الغموض مش إذن."""
    argv = list(sys.argv if argv is None else argv)
    env = os.environ if env is None else env
    raw = (env.get('GCE_VOICE_QC') or 'on').strip().lower()
    if raw in OFF_VALUES:
        return True, 'GCE_VOICE_QC=%s' % raw
    if FLAG in argv:
        return True, FLAG
    return False, ''


def marker_path(out_dir, ep):
    return os.path.join(out_dir, '%s%s' % (os.path.basename(str(ep).rstrip('/')), SUFFIX))


def record_skip(out_dir, ep, why, argv=None):
    """بيسجّل التخطّي في ملف. فشل الكتابة = استثناء: تخطّي مش مسجّل = فحص مش موجود."""
    os.makedirs(out_dir, exist_ok=True)
    p = marker_path(out_dir, ep)
    json.dump({'episode': os.path.basename(str(ep).rstrip('/')), 'reason': why,
               'at': time.strftime('%Y-%m-%dT%H:%M:%S'),
               'argv': list(sys.argv if argv is None else argv)[:20]},
              open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return p


if __name__ == '__main__':
    skip, why = decision()
    print('متخطّى: ' + ('أيوه — ' + why if skip else 'لأ'))
    sys.exit(0)
