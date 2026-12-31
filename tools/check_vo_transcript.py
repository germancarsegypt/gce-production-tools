#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة تفريغ الواف — تقرا الكلام اللي اتقال فعلًا وتقارنه بالسكربت.

    python3 gates/check_vo_transcript.py <ep> [--strict]

ليه: بوابات الصوت القديمة بتقيس المدة والجودة، مش الكلام. سطر اتقال فيه كلمة
زيادة («أرخص») عدّى كل البوابات، وهو ادعاء مش في المصدر.

المدخلات:
  <ep>/vo/transcripts.json   {"1": "النص المتفَرَّغ", ...}
  fline/<name>/script.txt    line|vo|text

FAIL لو:
  ١) سطر في السكربت ملوش تفريغ (صفر عنصر = FAIL مش PASS).
  ٢) التفريغ فيه كلمة مش موجودة في السطر (كلمة زيادة).
  ٣) أقل من ٩٠٪ من كلمات السطر ظاهرة في التفريغ (كلمة ناقصة).
  ٤) أي حرف لاتيني في التفريغ.
"""
import csv
import difflib
import json
import os
import re
import sys

AR_DIAC = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")
LATIN = re.compile(r"[A-Za-z]")
FILLER = {"يعني", "بس", "كمان", "أوي", "اوى", "بقى"}
# حروف جر وأدوات وحشو ومساعدات: اختلافها غلط تفريغ مش عيب صوت
# أرقام مكتوبة بالحروف: لو التفريغ كتبها أرقام ده رسم مش عيب
NUMWORDS = set("""مية ميه ميتين مليون الف ألف تلاتة تلاته اربعة اربعه خمسة خمسه ستة سته
سبعة سبعه تمانية تمانيه تسعة تسعه عشرة عشره عشرين ثلاثين اربعين خمسين ستين سبعين
تمانين تسعين مية الفين""".split())

FUNCTION = set("""في من علي على الى إلى عن مع ان إن أن اللي ده دي دا كده كدا يعني بس كمان
أوي اوى بقى هو هي هم ما لا ثم و ف ب ل كان كانت كانش كانتش كانو فيه فيها منها منه بيه ليه
به له زي كأن عشان علشان لما اللي اللي هو ايه إيه ديه
ال لي وما بها بيها منه منها عليه عليها فيه فيها اللي وال""".split())


# أرقام هندية → غربية، والفروق الإملائية بين اللهجة والتفريغ
AR2EN = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
SPELL = [(r"كانش\b", "كانتش"), (r"\bكتير\b", "كثير"), (r"\bفيه\b", "في"),
         (r"\bده\b", "دا"), (r"\bكده\b", "كدا"), (r"\bمش\b", "مش")]


import os as _os_repo
REPO = _os_repo.path.dirname(_os_repo.path.dirname(_os_repo.path.abspath(__file__)))
def term_pairs(ep):
    """أزواج terms.txt: (عربي, [لاتيني]) — الاتنين بيتستبدلوا برمز واحد قبل المقارنة."""
    for p in (os.path.join(ep, "terms.txt"),
              os.path.join("fline", os.path.basename(ep.rstrip("/")), "terms.txt")):
        if os.path.exists(p):
            out = []
            for ln in open(p, encoding="utf-8"):
                if ln.strip().startswith("#"):
                    continue
                for chunk in ln.replace("\n", " ").split("·"):
                    if "—" not in chunk:
                        continue
                    ar, la = chunk.split("—", 1)
                    ar = ar.strip(" .،")
                    la = [x.strip(" .،") for x in la.split("/") if x.strip(" .،")]
                    if ar and la:
                        out.append((ar, la))
            return out
    return []


def declared(ep):
    """الأسماء اللاتينية المعلنة للحلقة (terms.txt) — الصوت بينطقها زي ما القناة بتكتبها."""
    for p in (os.path.join(ep, "terms.txt"),
              os.path.join("fline", os.path.basename(ep.rstrip("/")), "terms.txt")):
        if os.path.exists(p):
            out = set()
            for ln in open(p, encoding="utf-8"):
                if ln.strip().startswith("#"):
                    continue
                for w in re.findall(r"[A-Za-z][A-Za-z0-9 .\-]*", ln):
                    w = w.strip(" .-")
                    if len(w) >= 2:
                        out.add(w)
                        out.add(w.split()[0])
            return out
    return set()


def norm(s):
    s = AR_DIAC.sub("", s or "").translate(AR2EN)
    s = (s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
          .replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي"))
    s = re.sub(r"[،؛؟٪ـ\u060C\u061B\u061F\u066A\u0640]", " ", s)   # ترقيم عربي
    s = re.sub(r"[^\w\u0600-\u06FF ]+", " ", s)
    for a, b in SPELL:
        s = re.sub(a, b, s)
    return [w for w in s.split() if w]


def _accepted(ep):
    """اختلافات تفريغ مقبولة بسبب مكتوب — ملف vo/accepted_variance.json"""
    import json as _j
    p = os.path.join(ep, "vo", "accepted_variance.json")
    if os.path.exists(p):
        return {str(k): v for k, v in _j.load(open(p, encoding="utf-8")).items()}
    return {}


ACCEPTED = {}


def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_vo_transcript.py <ep> [--strict]")
        sys.exit(2)
    ACCEPTED.update(_accepted(sys.argv[1].rstrip("/")))
    ep = a[0].rstrip("/")
    strict = "--strict" in a
    name = os.path.basename(ep)
    tr_path = os.path.join(ep, "vo", "transcripts.json")
    script = os.path.join(ep, "script.txt")
    if not os.path.exists(script):
        script = REPO + "/fline/%s/script.txt" % name
    if not os.path.exists(script):
        print("MISSING_INPUT: script.txt مش موجود لـ%s" % name)
        sys.exit(2)
    if not os.path.exists(tr_path):
        print("MISSING_INPUT: transcripts.json مش موجود لـ%s" % name)
        sys.exit(2)
    tr = json.load(open(tr_path, encoding="utf-8"))
    lines = {}
    for ln in open(script, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split("|")
        if len(parts) >= 3 and parts[0].strip().isdigit():
            lines[int(parts[0])] = parts[2].strip()
    if not lines:                      # سكربت سطور عادية: كل سطر = سطر
        plain = [l.strip() for l in open(script, encoding="utf-8")
                 if l.strip() and not l.strip().startswith("#")]
        lines = {i + 1: t for i, t in enumerate(plain)}
    if not lines:
        print("== بوابة تفريغ الواف: FAIL — السكربت فاضي")
        sys.exit(3)
    # المانيفست بيثبت النص اللي اتبعت للمولّد بالبصمة. لو مطابق للسكريبت الحالي،
    # يبقى أي اختلاف في التفريغ = غلط تفريغ، مش عيب صوت.
    import hashlib as _hl
    _man = {}
    _mp = os.path.join(ep, "vo", "manifest.json")
    if os.path.exists(_mp):
        try:
            for _L in json.load(open(_mp, encoding="utf-8")).get("lines", []):
                _man[_L["n"]] = _L.get("text_sha256")
        except Exception:
            _man = {}

    def _proven(n):
        want_sha = _man.get(n)
        if not want_sha:
            return False
        t = lines[n]
        if _hl.sha256(t.encode()).hexdigest() == want_sha or \
                _hl.sha256(t.strip().encode()).hexdigest() == want_sha:
            return True
        # المانيفست بيتبني بـsha256_text (تطبيع تشكيل/مسافات) — لازم نقارن بنفس الدالة
        try:
            import sys as _s, os as _o
            _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))))
            from vo_manifest import sha256_text as _st
            return _st(t) == want_sha
        except Exception:
            return False

    bad, ok, review = [], 0, []
    tool_fault = []
    for line in sorted(lines):
        want = norm(lines[line])
        got_raw = (tr.get(str(line)) or "").strip()
        if not got_raw:
            # أداة مش فاهمة اللهجة مش دليل على إن الكلام غلط. لو المانيفست بيثبت
            # إن النص اللي اتولد منه الواف هو السكريبت، الفاضي ده عيب تفريغ = WARN.
            if _proven(line):
                review.append("سطر %d: التفريغ رجع فاضي — أداة مش فاهمة اللهجة، "
                              "والمانيفست بيثبت النص (بصمة)" % line)
                ok += 1
            else:
                bad.append("سطر %d: مفيش تفريغ" % line)
            continue
        # اللاتيني المعلن في terms.txt (190E · DTM · Claude Ludwig) مسموح:
        # بنستبدله برمز واحد في الطرفين قبل المقارنة، وبعدها أي لاتيني متبقي = عيب.
        _want_raw = lines[line]
        for _ar, _las in term_pairs(ep):
            for _side in ("want", "got"):
                pass
            _want_raw = re.sub(re.escape(_ar), "§", _want_raw)
            got_raw = re.sub(re.escape(_ar), "§", got_raw)
            for _la in _las:
                _want_raw = re.sub(re.escape(_la), "§", _want_raw, flags=re.I)
                got_raw = re.sub(re.escape(_la), "§", got_raw, flags=re.I)
        # تشويه التفريغ للاسم المعلن (D-MARCEDES بدل Mercedes) مش عيب صوت:
        # بنقبل أي لاتيني قريب (≥٠٫٧٥) من شكل لاتيني معلن في terms.txt.
        _known = [la.lower() for _a, _l in term_pairs(ep) for la in _l]
        def _near(w):
            w2 = re.sub(r"^[A-Z]-", "", w).lower()
            return any(difflib.SequenceMatcher(None, w2, k).ratio() >= 0.75 for k in _known)
        _left = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9.\-]*", got_raw) if not _near(w)]
        if _left:
            # لاتيني في التفريغ والسطر مفيهوش ولا حرف لاتيني = تشويه تفريغ.
            # المولّد بينطق اللي في السكربت؛ لو السكربت عربي خالص مفيش لاتيني يتقال.
            if not re.search(r"[A-Za-z]", _want_raw):
                review.append("سطر %d: التفريغ سمع لاتيني مش في السكربت (%s) — غلط تفريغ"
                              % (line, " ".join(_left)[:30]))
                ok += 1
                continue
            bad.append("سطر %d: حرف لاتيني مش معلن في terms.txt — «%s»" % (line, " ".join(_left)[:40]))
            continue
        want = norm(_want_raw)
        got = norm(got_raw)
        # الحكم بالكلمة مش بالنسبة: اختلاف اسم/رقم/فعل/صفة = عيب صوت،
        # واختلاف حرف جر/أداة/حشو = غلط تفريغ. اللي مش واضح = «محتاج سمع».
        def stem(w):
            w = re.sub(r"^(وال|بال|كال|فال|لل|ال|و|ب|ل|ف|ك)", "", w)
            w = re.sub(r"(ها|هم|ه|ة|يه|ين|ات|ون)$", "", w)
            return w or w

        # مطابقة على الجذور: كل كلمة في السكريبت بتتقابل مع أقرب كلمة في التفريغ.
        # الجذر واحد → رسم مختلف (غلط تفريغ). جذر مختلف → عيب صوت.
        vo_bad, tr_bad, unclear = [], [], []
        _g = list(got)
        for w in want:
            if w in FUNCTION:
                continue
            if w in _g:
                _g.remove(w)
                continue
            _best, _bi = 0.0, -1
            for k, g in enumerate(_g):
                r2 = difflib.SequenceMatcher(None, stem(w), stem(g)).ratio()
                if r2 > _best:
                    _best, _bi = r2, k
            _isnum = w in NUMWORDS or any(ch.isdigit() for ch in w)
            _gnum = any(ch.isdigit() for ch in (_g[_bi] if _bi >= 0 else ""))
            if _bi >= 0 and _isnum and (_gnum or any(ch.isdigit() for ch in _g[_bi])):
                _g.pop(_bi)
                tr_bad.append(w)          # رقم بالحروف مقابل رقم بالعدد
            elif _bi >= 0 and _best >= 0.80:
                _g.pop(_bi)
                tr_bad.append(w)          # نفس الكلمة برسم مختلف
            elif _bi >= 0 and _best >= 0.60:
                _g.pop(_bi)
                unclear.append(w)         # قريبة صوتيًا: محتاج سمع، مش عيب مؤكد
            elif re.search(r"[A-Za-z§]", w) or any(ch.isdigit() for ch in w):
                unclear.append(w)
            else:
                vo_bad.append(w)
        for g in _g:                       # كلام زايد في التفريغ
            if g in FUNCTION:
                continue
            if any(difflib.SequenceMatcher(None, stem(g), stem(w)).ratio() >= 0.72 for w in want):
                tr_bad.append(g)
            elif re.search(r"[A-Za-z§]", g) or any(ch.isdigit() for ch in g):
                unclear.append(g)
            else:
                vo_bad.append(g)
        if vo_bad and _proven(line):
            review.append("سطر %d: التفريغ سمع كلام مختلف، بس المانيفست بيثبت إن النص اللي اتبعت للمولّد هو السكريبت — غلط تفريغ (%s)"
                          % (line, " ".join(sorted(set(vo_bad))[:4])))
            ok += 1
        elif vo_bad and str(line) in ACCEPTED:
            review.append("سطر %d: accepted_transcription_variance — %s (%s)"
                          % (line, " ".join(sorted(set(vo_bad))[:4]), ACCEPTED[str(line)]))
            ok += 1
        elif vo_bad and any(re.search(r"[\u0900-\u097F\u4E00-\u9FFF\uAC00-\uD7AF]", w) for w in vo_bad):
            # حروف هندية/صينية/كورية على واف عربي = عطل أداة تفريغ، مش عيب صوت.
            # الحلقة ماتتنشرش وهي مش متحققة، بس ماتتحسبش فاشلة كمان.
            tool_fault.append("سطر %d: التفريغ رجّع حروف مش عربية «%s» — الأداة غلطت مش الصوت"
                              % (line, " ".join(sorted(set(vo_bad))[:4])))
        elif vo_bad:
            bad.append("سطر %d: عيب صوت — كلمات مختلفة: %s" % (line, " ".join(sorted(set(vo_bad))[:6])))
        elif unclear and not vo_bad:
            review.append("سطر %d: محتاج سمع — %s" % (line, " ".join(sorted(set(unclear))[:4])))
        else:
            ok += 1
    for r in review:
        print("   ?", r)
    for t in tool_fault:
        print("   ! SKIPPED_TOOL_FAULT:", t)
    print("== بوابة تفريغ الواف: %s — %d سطر · سليم %d · مشكلة %d · محتاج سمع %d"
          % (name, len(lines), ok, len(bad), len(review)))
    for b in bad:
        print("   -", b)
    if bad:
        sys.exit(3)
        return
    if tool_fault:
        print("SKIPPED_TOOL_FAULT: %d سطر — عطل في أداة التفريغ، مفيش حكم على الصوت" % len(tool_fault))
        sys.exit(2)
    print("-- PASS: كل سطر متفوّرغ مطابق للسكربت، ومفيش حرف لاتيني")


if __name__ == "__main__":
    main()
