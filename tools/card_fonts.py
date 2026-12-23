# -*- coding: utf-8 -*-
"""اختيار الخط حسب النص.

NotoSansArabic-Bold مفيهوش حروف لاتينية خالص: "abcdefgh" و"zzzzzzzz" بيطلعوا نفس البكسل
بالظبط، يعني أي كلمة إنجليزي أو اسم موقع على كارت كان بيتّرسم مربعات فاضية.
DejaVuSans-Bold فيه الاتنين، فبنروح له بس لما السطر فيه حرف لاتيني.
"""
import re

FB_AR = '/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf'
FB_LA = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'

LATIN = re.compile(r'[A-Za-z]')


def has_latin(text):
    return bool(text) and bool(LATIN.search(str(text)))


def path_for(text):
    return FB_LA if has_latin(text) else FB_AR
