#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة اصطفاف الكارت مع السطر — خطوة ثابتة قبل أي رندر.

بتمسك الغلطة اللي حصلت في s100: بعد إضافة/حذف سطر، الكروت بتزحلق سطر واحد،
فالكارت بيشرح السطر اللي بعده — والشكل سليم فباقي البوابات بتعدّيها.

الفحص:
  ١) عدد الـbeats = عدد سطور السكربت.
  ٢) الكابشن لكل سطر = نص السكربت لنفس السطر.
  ٣) كل صورة وكل واف موجودين، ومفيش كارت متكرر.
  ٤) durations.csv بنفس العدد.
  ٥) المعنى: نص الكارت لازم يشترك في كلمة جذرية واحدة على الأقل مع سطره.
       ٠ كلمة مشتركة → رفض.
       ١ كلمة          → تحذير للمراجعة بالعين.
     الكروت المعلّمة closing=1 في card_texts.csv مستثناة.

الاستخدام:
    python3 gates/check_card_line.py queue_v6/s100 fline/s100/script.txt [--strict]
"""
import csv
import os
import re
import sys

TATWEEL = "\u0640"
ARD = "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669"


import os as _os_repo
REPO = _os_repo.path.dirname(_os_repo.path.dirname(_os_repo.path.abspath(__file__)))
def to_latin(s):
    s = (s or "").translate(str.maketrans(ARD, "0123456789"))
    return s.replace("\u066c", "").replace(",", "").replace("\u066b", ".")


def nums(txt):
    """كل الأرقام في نص، بعد توحيد الهندي → لاتيني وشيل الفواصل."""
    out = []
    for n in re.findall(r"\d+(?:\.\d+)?", to_latin(txt)):
        out.append(n.rstrip("0").rstrip(".") if "." in n else n.lstrip("0") or "0")
    return out
STRIP = " \t.\u060c\u061b:\u061f!\u00ab\u00bb"
PREFIX = "\u0648\u0628\u0644\u0643\u0641"          # و ب ل ك ف
ART = "\u0627\u0644"                              # ال


def norm(s):
    s = (s or "").replace(TATWEEL, "")
    for a, b in (("\u0623", "\u0627"), ("\u0625", "\u0627"), ("\u0622", "\u0627"),
                 ("\u0649", "\u064a"), ("\u0629", "\u0647")):
        s = s.replace(a, b)
    s = re.sub(r"[\u064b-\u0652]", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip(STRIP)


def stem(w):
    w = norm(w)
    for _ in range(6):
        if len(w) > 4 and w[0] in PREFIX:
            w = w[1:]
            continue
        if len(w) > 4 and w.startswith(ART):
            w = w[2:]
            continue
        break
    return w


STOP = {"من", "في", "على", "عن", "مع", "اللي", "ده", "دي", "كله", "كلها", "هنا", "فرق",
        "برضه", "بس", "ولا", "او", "ان", "انه", "كان", "كانت", "هو", "هي", "احنا", "انت",
        "مش", "ما", "لا", "بعد", "قبل", "زي", "قد", "ايه", "ليه", "فيه", "فيها", "عشان",
        "عند", "لحد", "دلوقتي", "كمان", "تاني", "بقي", "يبقي", "اكتر", "اقل", "نفس"}


def light(w):
    """تطبيع خفيف: شيل ال التعريف ووحّد النهايات (ي/ية · ه/ة · ين/ون)."""
    w = norm(w)
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه"), ("ؤ", "و"), ("ئ", "ي")):
        w = w.replace(a, b)
    if len(w) > 4 and w.startswith("ال"):
        w = w[2:]
    for a, b in (("ية", "ي"), ("يه", "ي"), ("اة", "اه"), ("ون", "ين")):
        if len(w) > 3 and w.endswith(a):
            w = w[: -len(a)] + b
    return w


def stems(txt):
    return {stem(w) for w in norm(txt).split() if len(stem(w)) >= 3}


def read_script(path):
    out = []
    for ln in open(path, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split("|")
        if len(parts) >= 3 and parts[0].strip().isdigit():
            out.append((int(parts[0]), parts[1].strip(), parts[2].strip()))
        else:
            _t = re.sub(r"^\s*\d+\s*[.)\-]\s*", "", ln)
            out.append((len(out) + 1, "", _t))
    return out


def main():
    if len(sys.argv) < 2:
        print("الاستخدام: check_card_line.py <ep> [script.txt]")
        return 2
    ep = sys.argv[1].rstrip("/")
    script = sys.argv[2] if len(sys.argv) > 2 else os.path.join(REPO, "fline", os.path.basename(ep), "script.txt")
    strict = "--strict" in sys.argv
    # الحلقة اللي مفيهاش script.txt: نقرا beats.csv كبديل — ونقول إننا قرينا بديل.
    if not os.path.exists(script):
        alt = os.path.join(ep, "beats.csv")
        if os.path.exists(alt):
            print("ملاحظة: مفيش script.txt — البوابة قرأت beats.csv كبديل (%s)" % alt)
            script = alt
        else:
            print("FAIL: مفيش script.txt ولا beats.csv")
            return 3
    rows = list(csv.DictReader(open(os.path.join(ep, "beats.csv"), encoding="utf-8-sig")))
    # وضع اللقطات: مفيش gid على أي سطر = الحلقة مش مبنية على كروت
    _shots_mode = not any((r.get("gid") or "").strip() for r in rows)
    if _shots_mode:
        print("ملاحظة: الحلقة بلقطات (مفيش gid) — قاعدة تكرار الكارت مش منطبقة")
    if script.endswith("beats.csv"):
        _b = list(csv.DictReader(open(script, encoding="utf-8-sig")))
        scr = [(int(r["line"]), "", (r.get("cap") or "").strip()) for r in _b]
    else:
        scr = read_script(script)
    bad, flags = [], []

    if len(rows) != len(scr):
        bad.append("عدد الـbeats (%d) ≠ عدد سطور السكربت (%d)" % (len(rows), len(scr)))

    # أرقام المصدر: numbers.csv (لكل كارت) — الحماية الحقيقية لكروت الأرقام
    src_all, src_by_card = set(), {}
    npath = os.path.join(ep, "numbers.csv")
    if os.path.exists(npath):
        for r in csv.DictReader(open(npath, encoding="utf-8-sig")):
            g = (r.get("card") or "").strip()
            ns = set(nums(r.get("number")) + nums(r.get("text")) + nums(r.get("unit")))
            src_all |= ns
            if g:
                src_by_card.setdefault(g, set()).update(ns)

    texts = {}
    ct = os.path.join(ep, "card_texts.csv")
    if os.path.exists(ct):
        for r in csv.DictReader(open(ct, encoding="utf-8-sig")):
            texts[(r.get("gid") or "").strip()] = r

    EP_SRC = [""]
    for _p in (os.path.join(REPO + "/fline", os.path.basename(ep), "sources.txt"),):
        if os.path.exists(_p):
            import sys as _sp2, os as _o2
            _sp2.path.insert(0, _o2.path.dirname(_o2.path.abspath(__file__)))
            from srclines import source_text as _st2
            EP_SRC[0] = _st2(_p)

    gids = {}
    missing_media = []
    print("== اصطفاف الكارت/السطر: %s (%d سطر)" % (ep, len(rows)))
    for i, r in enumerate(rows):
        cap = norm(r.get("cap"))
        want = norm(scr[i][2]) if i < len(scr) else None
        img = (r.get("img") or "").strip()
        # الكارت = عمود gid لو موجود (ep68)، وإلا اسم ملف الصورة (queue_v6)
        gid = (r.get("gid") or "").strip() or os.path.splitext(os.path.basename(img))[0]
        problems = []
        if want is not None and cap != want:
            problems.append("الكابشن مش سطر السكربت")
        if img and not os.path.exists(img):
            missing_media.append("الصورة مش موجودة: %s" % os.path.basename(img))
        # نفس الكارت على سطور متتالية = كارت واحد بيغطي كذا سطر (طبيعي).
        # المشكلة إن كارت يرجع تاني بعد ما اتغيّر.
        prev = gids.get("__prev__")
        # الحلقة اللي مفيهاش كروت (beats.csv من غير gid) شغالة بلقطات: ٨–١٠ لقطة
        # بتغطي ١٩ سطر، فرجوع اللقطة نفسها بعد لقطة تانية **هو التصميم** مش غلطة.
        # القاعدة بتفضل شغالة على حلقات الكروت زي ما هي.
        if _shots_mode:
            gids.setdefault("__seen__", set()).add(gid)
        elif gid and gid != prev:
            if gid in gids:
                problems.append("نفس الكارت رجع تاني بعد سطر %s" % gids[gid])
            else:
                gids[gid] = r.get("line") or str(i + 1)
        gids["__prev__"] = gid
        if i < len(scr) and scr[i][1]:
            _nm = scr[i][1]
            _manf = os.path.join(ep, "vo", "manifest.json")
            _mfile = None
            if os.path.exists(_manf):
                try:
                    import json as _j2
                    _mm = {int(x["n"]): x.get("file") for x in _j2.load(open(_manf, encoding="utf-8")).get("lines", [])}
                    _mfile = _mm.get(int(_nm))
                except Exception:
                    _mfile = None
            # عمود vo ممكن يكون اسم ملف ("line_001") مش رقم — int() عليه كان بيوقّع
            # البوابة بـValueError (CRASH) بدل ما ترفض. الأسماء بندوّر عليها زي ما هي.
            _cands = ([os.path.join(ep, "vo", _mfile)] if _mfile else []) + [os.path.join(ep, "vo", "%s.wav" % _nm)]
            if str(_nm).isdigit():
                _cands += [os.path.join(ep, "vo", "%s_l%02d.wav" % (os.path.basename(ep), int(_nm))),
                           os.path.join(ep, "vo", "a%03d.wav" % int(_nm))]
            vo = next((c for c in _cands if os.path.exists(c)), _cands[0])
            if not os.path.exists(vo):
                missing_media.append("الواف مش موجود (%s.wav)" % scr[i][1])

        note = ""
        row = texts.get(gid)
        first_of_block = (gid and gid != prev)
        if row and first_of_block and str(row.get("closing", "")).strip() == "1":
            # كارت الخاتمة مالوش سطر واحد — يتفحص على نص الحلقة كله
            ctext = row.get("text") or ""
            ep_text = " ".join(x[2] for x in scr) + " " + EP_SRC[0]
            ep_nums = set(nums(ep_text))
            miss_n = [n for n in nums(ctext) if n not in ep_nums]
            ep_stems = {light(w) for w in stems(ep_text)} - STOP
            miss_w = [w for w in ({light(x) for x in stems(ctext)} - STOP)
                      if w not in ep_stems and not re.fullmatch(r"[\d.]+", to_latin(w))]
            if miss_n:
                problems.append("خاتمة: أرقام مش في نص الحلقة (%s)" % " · ".join(miss_n))
            if len(miss_w) >= 3:
                problems.append("خاتمة: %d كلمات محتوى مش في نص الحلقة (%s)"
                                % (len(miss_w), " · ".join(miss_w[:6])))
            elif miss_w:
                flags.append("خاتمة: %d كلمة مش متلاقية (%s) — أقل من ٣، تحذير بس"
                             % (len(miss_w), " · ".join(miss_w)))
        elif row and first_of_block:
            # السطر ممكن يتعرض على كارت واحد أو اتنين (عمود text2) — الاتنين بيتقاسوا
            ctext = row.get("text") or ""
            _t2 = (row.get("text2") or "").strip()
            if _t2:
                ctext = (ctext + " · " + _t2).strip()
            cnums = nums(ctext)
            if cnums:
                # كارت أرقام: الشرط إن كل رقم على الكارت موجود في مصدره، مش كلمة مشتركة
                allowed = src_by_card.get(gid) or src_all
                miss = [n for n in cnums if n not in allowed]
                if miss and allowed:
                    problems.append("رقم على الكارت مش في المصدر (%s) — %s" % (" · ".join(miss), ctext[:26]))
            else:
                shared = stems(ctext) & stems(r.get("cap"))
                if not shared:
                    problems.append("الكارت مش بيشرح سطره — صفر كلمة مشتركة (%s)" % ctext[:28])
                elif len(shared) == 1:
                    flags.append("سطر %s: كلمة مشتركة واحدة بس (%s) — راجعها بعينك" % (r.get("line"), list(shared)[0]))
        if problems:
            bad.append("سطر %s: %s" % (r.get("line"), " · ".join(problems)))
        print("  %s %-3s %-28s %-20s %s" % ("FAIL" if problems else "ok  ", r.get("line"),
                                            cap[:28], gid, " · ".join(problems)))

    dpath = os.path.join(ep, "vo", "durations.csv")
    if os.path.exists(dpath):
        n = len(list(csv.DictReader(open(dpath, encoding="utf-8-sig"))))
        if n != len(scr):
            bad.append("durations.csv فيه %d سطر ≠ %d" % (n, len(scr)))

    if flags:
        print("-- تحذير (مش رفض):")
        for f in flags:
            print("   ?", f)
    if missing_media:
        print("MISSING_INPUT: %d صورة/واف مش موجود: %s"
              % (len(missing_media), " · ".join(missing_media[:6])))
        sys.exit(2)
    if bad:
        print("-- %d مشكلة:" % len(bad))
        for b in bad:
            print("   -", b)
        sys.exit(3)
    else:
        print("-- PASS: كل كارت ملزوق بسطره (%d/%d)" % (len(rows), len(scr)))


if __name__ == "__main__":
    # من غير sys.exit الكود اللي main بترجّعه بيترمى والأداة بتخرج ٠ = PASS كداب
    sys.exit(main())
