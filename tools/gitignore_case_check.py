#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`.gitignore`: قاعدة الامتداد لازم تمسك الحرفين.

**ليه:** في أرشيف ٣٠ ديسمبر ٢٠٢٦ كان في `.gitignore` سطر `*.jpg`، والصور اسمها
`.JPG`. السطر كان شكله شغال، و٩٠٠+ ملف عدّوا من تحته. الغلط مش في الملفات —
الغلط في القاعدة. نفس الحكاية في `*.mp4` مع `.MP4` و`*.zip` مع `.ZIP`: أي امتداد
مكتوب بحالة واحدة بيسيب الحالة التانية تعدّي، واللي بيعتمد على السطر مش هيعرف.

**القاعدة:** كل نمط `*.<امتداد>` في `.gitignore` لازم يمسك الحالتين
(`*.[jJ][pP][gG]`). النطاق ده مقصود: `*.mp4` معناها «أي ملف من النوع ده»، والملف
بييجي من كاميرا أو ويندوز أو تحميل، فحالة الحروف مش بإيدينا.

**إيه اللي مش موضوعنا:** أسماء ملفات محددة كتبناها بإيدينا (`voice_qc.json` ·
`tashkeel.csv` · `.githooks/private-patterns.txt` · `!tools/secret_scan.py`) —
حالة الحروف فيها ثابتة في الكود، وتغييرها لـ`[tT]` بيشوّش السطر من غير فايدة.
أول نسخة من الأداة كانت بتوقف على ١٩ من ١٩ سطر، منهم الأسماء دي — بوابة بتصرخ على
كل حاجة مابتوقفش حاجة.

**الرسالة بتقول إيه وفين:** رقم السطر، القاعدة زي ما هي، والشكل اللي بيمسك الحالتين.

كود الخروج: ٠ كل القواعد بتمسك الحالتين · ٣ فيه قاعدة بتفوّت · ٢ مش قادر أقرا
الملف («مش قادر» بتتعامل زي الفشل، مش زي النجاح).
"""
import argparse
import os
import re
import sys

STAR = re.compile(r'^\*\..*$')          # نمط «أي ملف من النوع ده»
EXT = re.compile(r'^\*\.([A-Za-z0-9]+)$')  # الامتداد لسه بحالة واحدة


def widened(ext):
    """mp4 → [mM][pP]4 — الأرقام تفضل زي ما هي."""
    return ''.join('[%s%s]' % (c.lower(), c.upper()) if c.isalpha() else c for c in ext)


def main():
    ap = argparse.ArgumentParser(description='قواعد .gitignore لازم تمسك الحرفين')
    ap.add_argument('--file', default=os.path.join(os.getcwd(), '.gitignore'))
    a = ap.parse_args()
    if not os.path.isfile(a.file):
        print('MISSING_INPUT: مفيش %s — مش قادر أفحص' % a.file, file=sys.stderr)
        return 2
    bad = []
    total = 0
    with open(a.file, encoding='utf-8') as f:
        for n, raw in enumerate(f, 1):
            line = raw.strip()
            if not line or line.startswith('#'):
                continue
            body = line[1:] if line.startswith('!') else line
            if not STAR.match(body):
                continue
            total += 1
            m = EXT.search(body)
            if not m:
                continue
            ext = m.group(1)
            if '[' in ext or not any(c.isalpha() for c in ext):
                continue
            if ext.islower() or ext.isupper():
                fixed = body.replace(m.group(0), '*.' + widened(ext))
                if line.startswith('!'):
                    fixed = '!' + fixed
                bad.append((n, line, fixed))
    if bad:
        for n, line, fixed in bad:
            print('FAIL %s:%d  %s  →  %s' % (a.file, n, line, fixed))
        print('%d قاعدة من %d بتفوّت الحالة التانية' % (len(bad), total))
        return 3
    print('OK — %d قاعدة امتداد كلها بتمسك الحرفين (%s)' % (total, a.file))
    return 0


if __name__ == '__main__':
    sys.exit(main())
