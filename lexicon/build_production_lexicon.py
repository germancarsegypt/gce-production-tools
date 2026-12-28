#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يولّد ملفات القاموس اللي خط الإنتاج بيقراها من terms_master.csv + wrong_forms.csv.

    python3 lexicon/build_production_lexicon.py

المشكلة اللي بيحلها: pipeline/lexicon_ar.json كان مكتوب بالإيد، وفيه مدخلات بتشاور على
أشكال ممنوعة (ترومبة ← طرمبة) بعد قرار «طلمبة في الاتنين». القاموس الكبير مكانش بيتقرا
خلاص. السكريبت ده بيوصل الاتنين ويضمن إن مفيش قيمة بتشاور على شكل في wrong_forms.

المخرجات:
  pipeline/lexicon_ar.json       ما بيسمعه الـASR ← الكتابة المعتمدة
  lexicon/tashkeel_forms.json  المصطلح ← الشكل المشكّل — **مرجع للمراجعة، مش إدخال للمحرك**
                                (متخزّن في lexicon/ عن قصد: أي ملف في pipeline/ بيتقرا أوتوماتيك)

تحذير مقاس (٢٣ ديسمبر): التشكيل ضيّر مع VoiceTut وlahgtna — VoiceTut قال «معادل تغيير»
بدل «ميعاد»، وlahgtna قال «فر سير» و«الأوديل». الشكل من غير تشكيل كان أنضف في الاتنين.
الفويس أوفر بياخد النص العادي؛ الملف ده للمراجعة والتصحيح بس.
"""
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MASTER = os.path.join(HERE, 'terms_master.csv')
WRONG = os.path.join(HERE, 'wrong_forms.csv')
OUT_AR = os.path.join(ROOT, 'pipeline', 'lexicon_ar.json')
OUT_TASH = os.path.join(HERE, 'tashkeel_forms.json')

DIAC = re.compile(r'[\u064B-\u0652\u0670\u0640]')
PAREN = re.compile(r'\([^)]*\)')


def norm(w):
    w = DIAC.sub('', w or '')
    w = w.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ة', 'ه').replace('ى', 'ي')
    return re.sub(r'\s+', ' ', w).strip()


def clean_term(t):
    """نشيل الشرح بين قوسين — «الكرسي (بتاع الموتور)» -> «الكرسي»."""
    return PAREN.sub('', t or '').strip()


def load_wrong_forms():
    """wrong -> correct، ومن غير الصفوف اللي فيها أكتر من كلمة أو تعليق في الشكل."""
    m = {}
    if not os.path.exists(WRONG):
        return m
    for r in csv.DictReader(open(WRONG, encoding='utf-8-sig')):
        bad = clean_term(r.get('الشكل الغلط'))
        good = clean_term(r.get('الصح'))
        if not bad or not good:
            continue
        if ' / ' in bad:                      # «الصمام الكهربي / كهربي»
            for part in bad.split(' / '):
                if part.strip():
                    m[part.strip()] = good
            continue
        m[bad] = good
    return m


def main():
    rows = list(csv.DictReader(open(MASTER, encoding='utf-8-sig')))
    wrong = load_wrong_forms()
    wrong_norm = {norm(k): v for k, v in wrong.items()}

    tashkeel = {}
    for r in rows:
        term = (r.get('المصطلح') or '').strip()
        shape = (r.get('الشكل المشكّل') or '').strip()
        if term and shape:
            tashkeel[term] = shape

    # المدخلات المكتوبة بالإيد: بنحافظ عليها، بس بنمرّر قيمها على wrong_forms
    ar = {}
    if os.path.exists(OUT_AR):
        raw = json.load(open(OUT_AR, encoding='utf-8'))
        ar = {k: v for k, v in raw.items() if not k.startswith('_')}

    remapped = []
    for k, v in list(ar.items()):
        fixed = wrong_norm.get(norm(v))
        if fixed and fixed != v:
            remapped.append((k, v, fixed))
            ar[k] = fixed

    # كل شكل غلط بيتضاف كمفتاح، وكل مصطلح معتمد بيتضاف كمفتاح لنفسه
    for bad, good in wrong.items():
        ar.setdefault(bad, good)
    for term in tashkeel:
        ar.setdefault(term, term)

    # فحص: مفيش قيمة بتشاور على شكل ممنوع
    bad_targets = [(k, v) for k, v in ar.items() if norm(v) in wrong_norm and wrong_norm[norm(v)] != v]

    ar_out = {
        "_note": ("مولّد من lexicon/terms_master.csv + lexicon/wrong_forms.csv — متعدّلوش بإيد. "
                  "المفتاح = اللي الـASR بيطلعه، القيمة = الكتابة المعتمدة. "
                  "شغّل lexicon/build_production_lexicon.py تاني بعد أي تعديل في القاموس."),
        "_generated_by": "lexicon/build_production_lexicon.py",
        "_counts": {"asr_corrections": len(ar), "tashkeel_forms": len(tashkeel)},
    }
    ar_out.update(dict(sorted(ar.items())))
    os.makedirs(os.path.dirname(OUT_AR), exist_ok=True)
    json.dump(ar_out, open(OUT_AR, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    tash_out = {
        "_note": ("الشكل المشكّل لكل مصطلح — مرجع للمراجعة والتصحيح، مش إدخال للمحرك. "
                  "متخزّن هنا في lexicon/ عن قصد، بعيد عن pipeline/ اللي بيتقرا أوتوماتيك. "
                  "اتقاس ٢٣ ديسمبر: التشكيل ضيّر مع VoiceTut و lahgtna (VoiceTut قال «معادل تغيير» "
                  "بدل «ميعاد»، و lahgtna قال «فر سير» و«الأوديل»). الفويس أوفر ياخد النص العادي. "
                  "مولّد من lexicon/terms_master.csv."),
        "_generated_by": "lexicon/build_production_lexicon.py",
        "_count": len(tashkeel),
    }
    tash_out.update(dict(sorted(tashkeel.items())))
    json.dump(tash_out, open(OUT_TASH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print('lexicon_ar.json      : %d مدخل' % len(ar))
    print('lexicon/tashkeel_forms.json: %d مصطلح' % len(tashkeel))
    print('قيم اتصححت من wrong_forms: %d' % len(remapped))
    for k, old, new in remapped[:10]:
        print('   %-12s %s -> %s' % (k, old, new))
    if bad_targets:
        print('!! قيم لسه بتشاور على شكل ممنوع: %d' % len(bad_targets), file=sys.stderr)
        for k, v in bad_targets[:10]:
            print('   ', k, '->', v, file=sys.stderr)
        return 3
    print('فحص: مفيش قيمة بتشاور على شكل ممنوع ✓')
    return 0


if __name__ == '__main__':
    sys.exit(main())
