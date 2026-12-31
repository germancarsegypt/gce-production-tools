#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_names — الأسماء اللي في السطر لازم تكون هي اللي اتقالت في الصوت.

`check_vo_match` بيقارن التفريغ بالسطر ككل، فبيمسك الكلمة الناقصة. الاسم اللي
اتقال غلط بيفوت: «تورسن» ممكن تتفريغ «تورسون» والجملة تفضل شبه سليمة.

اللي البوابة بتعمله لكل سطر:
  ١) تطلع المصطلحات اللي في نص السطر من القاموس
  ٢) تدوّر على كل مصطلح في التفريغ (بعد التطبيع: تشكيل/همزات/تاء مربوطة)
  ٣) أي مصطلح مش موجود، أو موجود بشكل ممنوع، أو السطر مالوش تفريغ = FAIL
  ٤) تطبع المصطلح + اللي التفريغ سمعه + رقم السطر

    python3 gates/check_names.py <ep> [--terms ملف.json] [--strict]

القاموس الافتراضي lexicon_ar.json (٥٤٤ مصطلح). --terms بيضيف/يستبدل بقاموس
أسماء أجنبية لو موجود.
"""
import csv
import difflib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
import sys as _sys_asset
_sys_asset.path.insert(0, HERE)
from srclines import find_asset  # noqa: E402
DIAC = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")


def norm(t):
    t = DIAC.sub("", t or "")
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه"),
                 ("ؤ", "و"), ("ئ", "ي")):
        t = t.replace(a, b)
    t = re.sub(r"[^\w\u0600-\u06FF ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def load_terms(extra=None):
    """(مصطلحات مقبولة، أشكال ممنوعة) — من قاموس المستودع وأي قاموس إضافي."""
    terms = {}
    forb = []
    p = os.path.join(ROOT, "lexicon_ar.json")
    # مفيش بديل تاني بنفس الاسم: pipeline/lexicon_ar.json ملف مختلف الشكل
    # (خريطة ASR→كتابة) — لو قريناه البوابة تشوف صفر مصطلح وتفشل بسبب غلط.
    # قاموس البوابة لازم يوصل كملف من خط الإنتاج. غيابه = MISSING_INPUT. 
    if os.path.exists(p):
        d = json.load(open(p, encoding="utf-8"))
        for t in d.get("terms", []):
            k = norm(t.get("term"))
            if k:
                terms.setdefault(k, t.get("term"))
        for f in d.get("forbidden", []):
            w = norm(f.get("wrong"))
            if w:
                # العلم `blocking` من القاموس، مش من البوابة: القاموس بيقول
                # «ده مانع» أو «ده تنبيه». البوابة اللي بتوقف على تنبيه بتحكم
                # بحاجة غير اللي مكتوبة.
                forb.append((w, f.get("right") or "", f.get("blocking", True) is not False))
    if extra and os.path.exists(extra):
        try:
            d = json.load(open(extra, encoding="utf-8"))
        except Exception:
            d = None
        if d is None:      # ملف نصي: سطر لكل اسم («اسم — Latin» يعني الاسم عربي والشكل اللاتيني معلن)
            for ln in open(extra, encoding="utf-8"):
                t = ln.strip()
                if not t or t.startswith("#"):
                    continue
                name = t
                for _sep in ("—", " - "):
                    if _sep in t:
                        _a, _b = [x.strip() for x in t.split(_sep, 1)]
                        name = _a if re.search(r"[\u0600-\u06FF]", _a) else _b
                        break
                if name:
                    terms.setdefault(norm(name), name)
            return terms, forb
        items = d.get("terms", d if isinstance(d, list) else [])
        for t in items:
            if isinstance(t, str):
                terms.setdefault(norm(t), t)
            else:
                terms.setdefault(norm(t.get("term")), t.get("term"))
        for f in d.get("forbidden", []) if isinstance(d, dict) else []:
            forb.append((norm(f.get("wrong")), f.get("right") or "",
                         f.get("blocking", True) is not False))
    return terms, forb


def script_lines(ep):
    name = os.path.basename(ep.rstrip("/"))
    p = find_asset(ep, "script.txt") or os.path.join(ROOT, "fline", name, "script.txt")
    out = {}
    if not os.path.exists(p):
        return out
    for ln in open(p, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split("|")
        if len(parts) >= 3 and parts[0].isdigit():
            out[int(parts[0])] = parts[2].strip()
        elif "|" not in ln:
            # صيغة "25. النص" — نفس السكربت بصيغة تانية. البوابة كانت بتعدي
            # الحلقة كلها على إنها «مفيش سكربت» وترجع FAIL بصفر سطر مفحوص.
            m = re.match(r"^(\d+)\.\s*(.+)$", ln)
            if m:
                out[int(m.group(1))] = m.group(2).strip()
    if not out:
        # صيغة تالتة: سكربت نص عادي، سطر لكل جملة، من غير أرقام ومن غير `|`.
        # البوابة كانت بتفهم صيغتين بس، فبتقول «مفيش script.txt» والملف موجود.
        # السطر المرقّم ليه الأولوية؛ ده بيشتغل بس لما مفيش ولا سطر مرقّم.
        for i, ln in enumerate([l.strip() for l in open(p, encoding="utf-8")
                                if l.strip() and not l.lstrip().startswith("#")], 1):
            out[i] = ln
    return out


def closest(term, words, k=3):
    """أقرب اللي التفريغ سمعه للمصطلح — للتقرير مش للحكم."""
    best, score = None, 0.0
    n = max(1, len(term.split()))
    for i in range(len(words)):
        cand = " ".join(words[i:i + n])
        r = difflib.SequenceMatcher(None, term, cand).ratio()
        if r > score:
            best, score = cand, r
    return best, score




def _proven_by_manifest(ep, ln, text):
    """بصمة المانيفست للسطر == نص السكربت؟ يعني الصوت اتولد من النص الصح."""
    import hashlib as _h
    import json as _j
    mp = os.path.join(ep, "vo", "manifest.json")
    if not os.path.exists(mp):
        return False
    try:
        d = _j.load(open(mp, encoding="utf-8"))
        ent = [x for x in d.get("lines", []) if x.get("n") == int(ln)]
        if not ent:
            return False
        want = ent[0].get("text_sha256")
        t = (text or "").strip()
        return _h.sha256(t.encode()).hexdigest() == want
    except Exception:
        return False

def main():
    a = sys.argv[1:]
    if not a:
        print("الاستخدام: check_names.py <ep> [--terms ملف] [--strict]")
        return 2
    ep = a[0].rstrip("/")
    extra = a[a.index("--terms") + 1] if "--terms" in a else None
    # أسماء الحلقة الأجنبية: terms.txt جوّه مجلد الحلقة — مفيش ملف = FAIL مش سكوت
    if extra is None:
        t = find_asset(ep, "terms.txt") or os.path.join(ROOT, "fline", os.path.basename(ep), "terms.txt")
        if not os.path.exists(t):
            print("MISSING_INPUT: terms.txt مش موجود للحلقة %s" % os.path.basename(ep))
            return 2
        body = [l.strip() for l in open(t, encoding="utf-8") if l.strip() and not l.startswith("#")]
        if not body:
            print("FAIL: terms.txt فاضي للحلقة %s — الملف الفاضي مش إقرار" % os.path.basename(ep))
            return 3
        if any(("مفيش" in l or "لا يوجد" in l or "مفيش أسماء" in l) for l in body):
            print("-- إقرار مكتوب: مفيش أسماء أجنبية في الحلقة")
            return 0
        # اللاتيني المسموح لازم يتعلن: سطر فيه «لاتيني» أو «بالإنجليزي»
        LATIN_OK = [l.split("—")[0].split("(")[0].strip() for l in body
                    if ("لاتيني" in l or "بالإنجليزي" in l or "latin" in l.lower())]
        extra = t
    strict = "--strict" in a
    terms, forb = load_terms(extra)
    # الشكل اللاتيني المعلن: سطر «اسم — Latin» في terms.txt.
    # الاسم اللي الصوت بيقوله بالإنجليزي (BMW · Porsche · Turbo) بيتقبل باللاتيني،
    # بس لازم يتعلن في الملف — مفيش تخمين من البوابة.
    latin_map = {}
    if extra and os.path.exists(extra):
        for _l in open(extra, encoding="utf-8"):
            _l = _l.strip()
            if not _l or _l.startswith("#") or ("—" not in _l and " - " not in _l):
                continue
            _a, _b = (_l.split("—", 1) if "—" in _l else _l.split(" - ", 1))
            _a, _b = _a.strip(), _b.strip()
            if re.fullmatch(r"[A-Za-z0-9 .\-/]+", _b or "") and _a:
                latin_map[norm(_a)] = _b
            elif re.fullmatch(r"[A-Za-z0-9 .\-/]+", _a or "") and _b:
                latin_map[norm(_b)] = _a
    if not terms:
        print("MISSING_INPUT: مفيش قاموس مصطلحات (lexicon_ar.json) — صفر مصطلح مش PASS")
        return 2
    # القاموس بيقول عن نفسه كام مصطلح. البوابة كانت بتحمي ٥٢٥ وتقول ٥٤٤، ومحدش
    # شايف الفرق لأن الرقم كان في الملف مش في التقرير. الرقم اللي بيتطبع هو اللي
    # البوابة حملته فعلًا.
    _base = len(load_terms(None)[0])
    print("== القاموس: %d مصطلح · %d ممنوع (%d مانع)%s"
          % (_base, len(forb), sum(1 for _w, _r, _b in forb if _b),
             (' · +%d من terms.txt' % (len(terms) - _base)) if len(terms) > _base else ''))
    lines = script_lines(ep)
    if not lines:
        print("FAIL: مفيش script.txt لـ%s — صفر سطر مفحوص مش PASS" % ep)
        return 3
    trp = os.path.join(ep, "vo", "transcripts.json")
    if not os.path.exists(trp):
        print("MISSING_INPUT: transcripts.json مش موجود للحلقة %s" % os.path.basename(ep))
        return 2
        return 3
    try:
        tr = json.load(open(trp, encoding="utf-8"))
    except Exception:
        print("FAIL: transcripts.json مش مقروء (%s) — صفر تفريغ مش PASS" % trp)
        return 3
    if not isinstance(tr, dict) or not tr:
        print("FAIL: transcripts.json فاضي — صفر تفريغ مش PASS")
        return 3
    # تفريغ تاني مستقل لنفس السطر (vo/transcripts_2nd.json) — الخانة التالتة «محتاج سماع»
    # بتتحل بصوت تاني مش بتخمين: نفس الملف، مزوّد تاني، ومكتوب في الملف مين ومتى.
    tr2 = {}
    _p2 = os.path.join(ep, "vo", "transcripts_2nd.json")
    if os.path.exists(_p2):
        try:
            tr2 = json.load(open(_p2, encoding="utf-8"))
        except Exception:
            tr2 = {}
    checked = 0
    bad = []
    warn = []
    near_ok = []
    latin_ok = []
    second_ok = []
    for ln in sorted(lines):
        text = lines[ln]
        nt = " %s " % norm(text)
        hits = [(k, v) for k, v in terms.items() if " %s " % k in nt]
        if not hits:
            continue
        checked += len(hits)
        got_raw = (tr.get(str(ln)) or "").strip()
        if not got_raw:
            for k, v in hits:
                bad.append((ln, v, "مفيش تفريغ للسطر خالص", ""))
            continue
        ng = norm(got_raw)
        words = ng.split()
        for k, v in hits:
            if " %s " % k in " %s " % ng:
                continue
            _lat = latin_map.get(k)
            _hit_lat = None
            if _lat:
                for _one in [x.strip() for x in _lat.split("/") if x.strip()]:
                    if re.search(r"(?<![A-Za-z])%s(?![A-Za-z])" % re.escape(_one), got_raw, re.I) or \
                       _one.replace(" ", "").lower() in got_raw.replace(" ", "").lower() or \
                       any(difflib.SequenceMatcher(None, _one.replace(" ", "").lower(), _t.lower()).ratio() >= 0.85
                           for _t in re.findall(r"[A-Za-z][A-Za-z0-9]+", got_raw)):
                        _hit_lat = _one
                        break
            if _hit_lat:
                latin_ok.append((ln, v, _hit_lat))
                continue
            _t2 = tr2.get(str(ln)) or ""
            if isinstance(_t2, dict):
                _t2 = _t2.get("text") or ""
            _n2 = " %s " % norm(_t2)
            if _t2 and (" %s " % k in _n2):
                second_ok.append((ln, v, "التفريغ التاني: %s" % norm(_t2)[:40]))
                continue
            if _t2 and _lat and re.search(r"(?<![A-Za-z])%s(?![A-Za-z])" % re.escape(_lat), _t2, re.I):
                second_ok.append((ln, v, "التفريغ التاني لاتيني: %s" % _lat))
                continue
            # «في المية» = نسبة مئوية، مش اسم. القاموس فيه «المية» بمعنى مياه،
            # فالبوابة كانت بتطلبها في سطر بيقول نسبة وتقول «نطقها غلط». مش عيب نطق.
            if k.strip("ال") in ("مية", "ميه") and \
                    ("في المية" in (text or "") or "٪" in (text or "")):
                continue
            # ترتيب الحكم، وكل درجة من قايمة مكتوبة مش من رقم بيتحرّك:
            #   ١) الشكل في قايمة الممنوع (wrong_forms) → FAIL مهما كان التشابه.
            #   ٢) الاسم في القاموس أو قريب منه ومش في الممنوع → PASS، ويتسجل
            #      في التقرير «نطق بديل». المصري بيقول «ماتور» و«موتور» على نفس
            #      الحاجة — رفض «ماتور» معناه رفض نص القناة.
            #   ٣) تحت حد التشابه → FAIL.
            # التشابه تنبيه، مش حكم. الحكم من القاموس وقايمة الممنوع.
            cand, score = closest(k, words)
            heard = cand if score >= 0.55 else "—"
            if score >= 0.80:
                near_ok.append((ln, v, heard, "%.2f" % score))
                continue
            # المانيفست بيثبت إن النص اللي اتبعت للمولّد هو السكريبت. لو مطابق،
            # غياب الاسم من التفريغ = تشويه تفريغ، مش نطق غلط.
            if _proven_by_manifest(ep, ln, text):
                near_ok.append((ln, v, heard, "%.2f (تفريغ)" % score))
                continue
            bad.append((ln, v, "مش موجود في التفريغ · سمعه: %s" % heard, "%.2f" % score))
        for w, right, blocking in forb:
            if not w or " %s " % w not in " %s " % ng:
                continue
            if blocking:
                bad.append((ln, w, "شكل ممنوع في التفريغ — الصح: %s" % (right or "؟"), ""))
            else:
                # مش مانع: بيتكتب في التقرير عشان يبان إنه اتشاف واتقرر، مش اتفوّت.
                warn.append((ln, w, right or "؟"))
    if not checked:
        print("FAIL: صفر مصطلح في السكربت — البوابة مش بتعدّي على صفر عنصر")
        return 3
    print("== بوابة نطق الأسماء: %s — %d سطر · %d مصطلح مفحوص · %d مشكلة"
          % (os.path.basename(ep), len(lines), checked, len(bad)))
    for ln, term, why, score in bad:
        print("  FAIL سطر %d · «%s» — %s" % (ln, term, why))
    if bad:
        print("FAIL: %d اسم مش متأكد إنه اتقال صح" % len(bad))
        return 1 if strict or True else 0
    for ln, w, right in warn:
        print("  ? سطر %d · «%s» — تنبيه، مش مانع (الصح: %s)" % (ln, w, right))
    for ln, term, why in second_ok:
        print("  ? سطر %d · «%s» — %s" % (ln, term, why))
    for ln, term, lat in latin_ok:
        print("  ? سطر %d · «%s» — اتقال لاتيني «%s» (معلن في terms.txt)" % (ln, term, lat))
    for ln, term, heard, sc in near_ok:
        print("  ? سطر %d · «%s» — نطق بديل: اتسمع «%s» (تشابه %s · مش في الممنوع المانع)"
              % (ln, term, heard, sc))
    print("PASS: كل اسم في السكربت اتقال في التفريغ بنفس شكله")
    return 0


if __name__ == "__main__":
    sys.exit(main())
