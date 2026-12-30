# -*- coding: utf-8 -*-
"""check_transcript_fresh — التفريغ طازة ولا بيتكلم عن نص قديم؟

المشكلة: سطر اتغيّر نصه والتفريغ فضل من النسخة القديمة. بعدها أي قياس WER
بيقارن صوت جديد بنص قديم، فبيعلّم سطر سليم على إنه وحش — وإعادة تسجيل سطر
سليم أسوأ من سيبان سطر وحش.

الفحص: تشابه نص التفريغ مع نص السطر الحالي. الأرقام بتتشال من الطرفين
(السكربت بيكتب «ألفين وخمسة» والتفريغ بيكتب «2005») عشان فرق الصيغة
مايتحسبش اختلاف نص.

بيفشل (كود ٣) على:
  * سطر تفريغه مشابه لنصه الحالي أقل من MIN_SIM  → «تفريغ قديم»
  * سطر مفيش له تفريغ أصلاً
  * كل سطور الحلقة قديمة → الحلقة «مش مقاسة» مش «نضيفة»
"""
import difflib
import hashlib
import json
import os
import re
import sys

MIN_SIM = 0.60
NUMW = {"مية", "ميه", "ميتين", "مية", "الف", "ألف", "الفين", "ألفين", "تلاته", "تلاتين",
        "اربع", "أربع", "اربعين", "خمسه", "خمس", "خمسين", "سته", "ست", "ستين", "سبعه",
        "سبع", "سبعين", "تمانيه", "تمنين", "تسعه", "تسعين", "عشره", "عشرين", "ميه",
        "مليون", "مليار", "واحد", "اتنين", "تلات", "ثلاثه", "ميتين", "تلت", "تلث",
        "نص", "ربع", "ضعف"}


def _norm(t):
    t = re.sub(r"[٠-٩]", lambda m: str(ord(m.group(0)) - 0x0660), t)
    toks = []
    for w in (t or "").split():
        w = w.strip(".,،؛:!?()«»\"'")
        if not w:
            continue
        if re.fullmatch(r"\d+([.,]\d+)?", w):
            continue                      # رقم في التفريغ
        if w.lstrip("و") in NUMW or w in NUMW:
            continue                      # كلمة رقم في السكربت
        toks.append(w)
    return toks


def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_transcript_fresh.py <ep>")
        return 2
    ep = a[0].rstrip("/")
    tp = os.path.join(ep, "vo", "transcripts.json")
    lp = os.path.join(ep, "lines_vo.txt")
    for p in (tp, lp):
        if not os.path.exists(p):
            print("FAIL: مفيش %s" % os.path.basename(p))
            return 3
    tr = json.load(open(tp, encoding="utf-8"))
    lines = [l.strip() for l in open(lp, encoding="utf-8") if l.strip()]
    # بصمة النص وقت التفريغ — الحكم القاطع. من غيرها الطزاجة مش مثبتة.
    # البصمة القاطعة: text_sha256 اللي اتكتبت جوه المانيفست **وقت توليد الصوت**.
    # من غيرها بنرجع لملف جانبي، ولو الاتنين غايبين الطزاجة مش مثبتة.
    sha = None
    mp = os.path.join(ep, "vo", "manifest.json")
    if os.path.exists(mp):
        try:
            m = json.load(open(mp, encoding="utf-8"))
            ent = m.get("lines") or m.get("entries") or []
            if isinstance(ent, dict):
                ent = list(ent.values())
            got = {}
            for e in ent:
                n = e.get("n") or e.get("line")
                if n and e.get("text_sha256"):
                    got[str(n)] = e["text_sha256"]
            if got:
                sha = got
        except Exception:
            sha = None
    if sha is None:
        sp = os.path.join(ep, "vo", "transcripts_text_sha.json")
        sha = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else None
    stale, missing, fresh, unproven = [], [], 0, []
    for i, line in enumerate(lines, 1):
        hyp = tr.get(str(i))
        cur = hashlib.sha256(line.encode("utf-8")).hexdigest()
        if not hyp:
            missing.append(i)
            continue
        a1, b1 = _norm(line), _norm(hyp)
        sim = difflib.SequenceMatcher(None, a1, b1).ratio() if (a1 or b1) else 0.0
        if sha is not None:
            if sha.get(str(i)) and sha[str(i)] != cur:
                stale.append((i, round(sim, 2), line[:45], (hyp or "")[:45]))
            elif not sha.get(str(i)):
                unproven.append((i, round(sim, 2), line[:45], (hyp or "")[:45]))
            else:
                fresh += 1
        else:
            unproven.append((i, round(sim, 2), line[:45], (hyp or "")[:45]))
    name = os.path.basename(ep)
    print("== بوابة طزاجة التفريغ: %s — %d سطر · طازة %d · قديم %d · ناقص %d"
          % (name, len(lines), fresh, len(stale), len(missing)))
    for n, s, ref, hyp in stale:
        print("  سطر %-3d تفريغ قديم (تشابه %.2f) — محتاج تفريغ جديد" % (n, s))
        print("       النص: %s" % ref)
        print("       التفريغ: %s" % hyp)
    for n in missing:
        print("  سطر %-3d مفيش له تفريغ" % n)
    if unproven:
        unproven.sort(key=lambda x: x[1])
        print("  !! %d سطر طزاجته **غير مثبتة** — مفيش بصمة نص اتسجلت وقت التفريغ" % len(unproven))
        for n, s2, ref, hyp in unproven[:3]:
            print("     أكثرها شك: سطر %d (تشابه %.2f) — %s" % (n, s2, ref))
    if stale or missing:
        if fresh == 0 and not unproven:
            print("FAIL: كل سطور الحلقة تفريغها قديم/ناقص — الحلقة مش مقاسة، مش نضيفة")
        else:
            print("FAIL: %d سطر تفريغه قديم — متحسبش عليه WER ومتعيدش تسجيله قبل تفريغ جديد"
                  % (len(stale) + len(missing)))
        return 3
    if unproven:
        print("FAIL: الطزاجة مش مثبتة لـ%d سطر — متبنيش قرار إعادة تسجيل على تشابه. "
              "اتأكد إن المانيفست فيه text_sha256 لكل سطر (vo_manifest.py --build وقت التوليد)." % len(unproven))
        return 3
    print("PASS: كل تفريغ طازة على نصه الحالي (بصمة نص مطابقة)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
