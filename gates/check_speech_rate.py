#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_speech_rate — معدل الكلام لكل سطر، من غير تفريغ.

التفريغ الآلي على عربي مصري مش دقيق (١٩ من ٢٤ سطر «محتاج سمع»)، فالبوابة دي
بتقيس حاجة تقدر تقيسها: **كلمة/ثانية لكل سطر**. نفس الصوت بيرمي معدل شبه ثابت،
فالسطر اللي معدله بعيد ٣ انحرافات عن وسيط الحلقة = فيه مشكلة حقيقية: واف أطول،
أو واف مقطوع، أو نص السطر مش هو اللي اتقال.

    python3 gates/check_speech_rate.py <ep> [--z 3] [--min 1.0] [--max 6.0]
"""
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from read_lines import read_lines as _rl, read_texts as _rt  # noqa: E402


def lines_of(ep):
    # قارئ واحد لكل البوابات: lines_vo → lines → script → beats.
    lines, _src, _e = _rl(ep)
    return lines if lines else []
    return lines


def main(argv):
    if len(argv) < 2:
        print("usage: check_speech_rate.py <ep> [--z N]")
        return 2
    ep = argv[1].rstrip("/")
    z = float(argv[argv.index("--z") + 1]) if "--z" in argv else 3.0
    lo = float(argv[argv.index("--min") + 1]) if "--min" in argv else 1.0
    hi = float(argv[argv.index("--max") + 1]) if "--max" in argv else 6.0
    mp = os.path.join(ep, "vo", "manifest.json")
    if not os.path.exists(mp):
        print("MISSING_INPUT: مفيش vo/manifest.json — مفيش مدد موثّقة")
        return 2
    man = json.load(open(mp, encoding="utf-8"))
    lines = lines_of(ep)
    if not lines:
        print("MISSING_INPUT: مفيش نص في أي ملف (lines_vo · lines · script · beats)")
        return 2
    entries = [e for e in man.get("lines") or [] if e.get("n")]
    if len(entries) != len(lines):
        print("FAIL: المانيفست فيه %d سطر والنص %d — مش نفس الحلقة" % (len(entries), len(lines)))
        return 3
    rates, rows = [], []
    for e in entries:
        n = int(e["n"])
        w = len(lines[n - 1].split())
        d = float(e.get("dur") or 0)
        if d <= 0 or w == 0:
            print("FAIL: سطر %d مالوش مدة أو مالوش كلام (dur=%.3f words=%d)" % (n, d, w))
            return 3
        r = w / d
        rates.append(r)
        rows.append((n, w, d, r))
    # الوسيط والانحراف المطلق عن الوسيط (MAD) مش المتوسط والانحراف المعياري:
    # السطر الشارد نفسه بيكبّر الانحراف المعياري فيعدّي. جرّبتها — سطر مدته
    # اتضاعفت مرّت PASS. الوسيط مش بيتحرك مع القيمة الشاذة.
    mean = statistics.median(rates)
    mad = statistics.median([abs(r - mean) for r in rates]) or 1e-9
    sd = 1.4826 * mad
    bad = []
    for n, w, d, r in rows:
        zz = abs(r - mean) / sd
        if r < lo or r > hi:
            bad.append("سطر %d: معدل %.2f كلمة/ثانية بره النطاق %.1f–%.1f (%d كلمة في %.2f ث)"
                       % (n, r, lo, hi, w, d))
        elif zz > z:
            bad.append("سطر %d: معدل %.2f بعيد %.1f انحراف عن وسيط الحلقة %.2f (%d كلمة في %.2f ث)"
                       % (n, r, zz, mean, w, d))
    print("== بوابة معدل الكلام: %s — %d سطر · وسيط %.2f كلمة/ثانية · انحراف %.2f"
          % (os.path.basename(ep), len(rows), mean, sd))
    if bad:
        for b in bad[:12]:
            print("  FAIL %s" % b)
        print("FAIL: %d سطر معدله مش طبيعي — الصوت أو النص محتاج مراجعة" % len(bad))
        return 3
    print("PASS: كل سطر معدله داخل %.1f انحراف عن المتوسط — مفيش واف شارد" % z)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
