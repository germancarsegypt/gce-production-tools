#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة الكابشن — الوصلة اللي كانت ناقصة: `caption_spellcheck` على حلقة.

**المشكلة:** `gates/caption_spellcheck.py` بياخد `--text`/`--file`/`--manifest`،
ومشغّل البوابات بينده على البوابات بمجلد الحلقة. يعني البوابة موجودة، ليها منطق،
ومحدش يقدر ينادي عليها من الخط — وده اللي خلّى أربع غلطات إملائية توصل لفيديوهات
منشورة.

**القرار المتقاس (١ يناير):** على ٢١ كابشن حقيقي من `s100`: صفر مانع، rc=0.
وبشكل مانع محقون («الطرمبة»): rc=1 و`BLOCK ... known_wrong -> الطلمبة`.
و`--strict` على النضيف بيرجّع rc=1 — يعني **`--strict` ممنوع**، البوابة بتشتغل
على قايمة الأشكال المانعة، والتخمين الحرفي بيصرخ على الكلام السليم.

**المدخل الناقص مش نجاح:** حلقة مفيهاش كابشنات → **rc=4 (COULD NOT RUN)**،
زي أي بوابة تانية في المشغّل.

    python3 gates/check_captions.py queue_v6/s100

كود الخروج: 0 نضيف · 3 فيه شكل مانع · 4 مفيش كابشنات · 1 خطأ.
"""
import csv
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, "caption_spellcheck.py")
COLS = ("cap", "caption", "title", "sub")


def captions(ep):
    """نص الكابشن من `cards.csv` (الأعمدة المعروفة) وإلا `lines.txt`."""
    out = []
    cards = os.path.join(ep, "cards.csv")
    if os.path.exists(cards):
        with open(cards, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                for c in COLS:
                    v = (r.get(c) or "").strip()
                    if v:
                        out.append(v)
    return out


def main(argv):
    if len(argv) < 2:
        print("الاستخدام: check_captions.py <مجلد الحلقة>")
        return 1
    ep = argv[1].rstrip("/")
    if not os.path.isdir(ep):
        print("COULD NOT RUN: مجلد مش موجود — %s" % ep)
        return 4
    if not os.path.exists(GATE):
        print("COULD NOT RUN: مفيش gates/caption_spellcheck.py")
        return 4
    # الكابشن = اللي بيتحرق على الشاشة، ومصدره `cards.csv`. `lines.txt` هو نص
    # الحلقة مش الكابشن — فحصه وسمّيه «كابشن» قياس على حاجة تانية. مفيش cards.csv
    # = مش مقاسة (٤)، مش PASS. (اتكشف بمجلد فيه lines.txt بس.)
    if not os.path.exists(os.path.join(ep, "cards.csv")):
        print("COULD NOT RUN: مفيش cards.csv في %s — مفيش كابشنات تتفحص (lines.txt نص الحلقة مش الكابشن)" % ep)
        return 4
    caps = captions(ep)
    if not caps:
        # مدخل ناقص = مش مقاسة. مش PASS.
        print("COULD NOT RUN: مفيش كابشنات في %s (لا cards.csv ولا lines.txt)" % ep)
        return 4
    fd, tmp = tempfile.mkstemp(prefix="caps_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(caps) + "\n")
        # بدون --strict بقصد: المتقاس إنه بيصرخ على الكلام السليم.
        r = subprocess.run([sys.executable, GATE, "--file", tmp],
                           capture_output=True, text=True)
        out = (r.stdout or "") + (r.stderr or "")
        blocks = [ln for ln in out.splitlines() if ln.startswith("BLOCK")]
        for b in blocks[:6]:
            print(b)
        if r.returncode == 4:
            # البوابة نفسها قالت «مش قادر» — بنمرّرها زي ما هي. تحويلها لـ٣
            # بيخلّي «مش قادر» تبان فشل، و«مش قادر» ≠ فشل ≠ نجاح.
            print("COULD NOT RUN: البوابة قالت مش قادر (٤)")
            return 4
        if r.returncode != 0:
            print("FAIL: %d كابشن · %d شكل مانع" % (len(caps), len(blocks)))
            return 3
        print("PASS: %d كابشن · ٠ شكل مانع" % len(caps))
        return 0
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main(sys.argv))
