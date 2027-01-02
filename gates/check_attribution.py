# -*- coding: utf-8 -*-
"""بوابة النسبة: كل صورة بتتعرض لازم صاحبها يتسمّى في الوصف — قبل الرندر.

    python3 gates/check_attribution.py <ep> [--credits]

الحلقة اللي مش قانوني تنشرها مش المفروض تترندر. الرندر هو اللي بيخلّي الناس
تفكر إن الشغل خلص، فالبوابة دي بتقف قبله.

بيقرا:
  - ملفات التخطيط: `beats.csv` · `shots*.csv` · `opening.json` · `figures.json`
    · `card_frames.json` → الصور اللي بتتعرض فعلاً
  - `sources.csv` → ترخيص كل صورة وصاحبها
  - `description.txt` → الوصف اللي هيتنشر

قاعدة: أي ترخيص فيه «BY» (CC BY · CC BY-SA · CC BY-ND · CC BY-NC…) أو «©»
أو «all rights reserved» بيطلب نسبة. الترخيص اللي مش بيطلب نسبة: CC0 · Public domain.

الحالات:
  PASS  rc=0  كل صورة معروضة ترخيصها معروف وصاحبها مذكور
  FAIL  rc=3  صورة معروضة ملهاش صف مصدر · أو صاحبها مش مذكور · أو صفر صور
  COULD NOT RUN rc=4  مفيش img_sources.csv أو ملفات تخطيط أو description.txt

ملف التراخيص: `img_sources.csv` وبس. `sources.csv` ملف مصادر الكلام — مش بيتقرا هنا،
ومفيش fallback عليه: fallback بيشتغل لغاية ما حد يعدّل الملف الغلط.

`--credits` بيطبع بلوك النسبة جاهز للّزق في الوصف، وبس.
"""
import csv
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ATTR_PATTERNS = ("by", "©", "all rights reserved", "حقوق محفوظة")


def norm(s):
    return (s or "").strip()


UNKNOWN_WORDS = ("unknown", "مجهول", "غير معروف", "not recorded", "غير مسجل", "?")


def is_unknown(license_txt):
    low = norm(license_txt).lower()
    if not low:
        return True
    return any(w in low for w in UNKNOWN_WORDS)


def requires_attribution(license_txt):
    low = norm(license_txt).lower()
    if not low:
        return False
    for pat in ("©", "all rights reserved", "حقوق محفوظة"):
        if pat in low:
            return True
    tokens = re.findall(r"[a-z]+", low)
    return "by" in tokens


def author_key(author):
    """الاسم اللي المفروض يتكتب — من غير بلد/وصف."""
    a = norm(author)
    if not a:
        return ""
    a = a.split(" from ")[0].split(",")[0].strip()
    return a


def licence_file(ep):
    """ملف تراخيص الصور — `img_sources.csv` وبس.

    `sources.csv` بقى ملف مصادر الكلام (line, kind, text, url…). أي fallback عليه
    بيشتغل لغاية ما حد يعدّل الملف الغلط، وبعدها البوابة بتشهد على حاجة مش موجودة.
    ملف واحد، واسمه واحد، ولو مش موجود يبقى COULD NOT RUN.
    """
    p = os.path.join(ep, "img_sources.csv")
    if os.path.exists(p):
        head = next(csv.reader(open(p, encoding="utf-8-sig")), [])
        cols = [h.strip().lower() for h in head]
        if "img" in cols:
            return p, ""
        if "file" in cols:
            # بديل معلن: الملف بيسمّي العمود file. البوابة بتقراه وبتقول كده في التقرير.
            return p, "COL:file"
        return None, "%s/img_sources.csv مفيش فيه عمود `img` ولا `file` (أعمدته: %s)" % (
            ep, " · ".join(h.strip() for h in head if h.strip()))
    if os.path.exists(os.path.join(ep, "sources.csv")):
        return None, ("%s مفيش فيه img_sources.csv — sources.csv بقى ملف مصادر الكلام بس، "
                      "ومش بيتقرا كتراخيص صور" % ep)
    return None, "%s مفيش فيه img_sources.csv" % ep


def placement_sha(ep):
    """بصمة كل ملفات التخطيط مع بعض.

    بصمة beats.csv لوحدها مش كفاية: صورة ممكن تتضاف في shots_v2.csv والإعفاء يفضل شغّال.
    """
    files = placement_files(ep)
    if not files:
        return None
    h = hashlib.sha256()
    for fp in files:
        h.update(os.path.basename(fp).encode())
        h.update(open(fp, "rb").read())
    return h.hexdigest()


def find_exemption(ep):
    """إعفاء مربوط ببصمة beats.csv، مش بالاسم.

    حلقة من غير صور مش حلقة صورها مش مرخّصة. بس الإعفاء يبقى خاصية للملف:
    لو beats.csv اتغيّر (صورة اتضافت) البصمة تتغيّر والإعفاء يسقط لوحده.
    """
    xp = os.path.join(ROOT, "gates", "exemptions.csv")
    if not os.path.exists(xp):
        return None, None
    sha = placement_sha(ep)
    for r in csv.DictReader(open(xp, encoding="utf-8-sig")):
        if norm(r.get("gate")) != "check_attribution":
            continue
        if norm(r.get("placement_sha256") or r.get("beats_sha256")) == sha:
            return r, sha
    return None, sha


IMG_RE = re.compile(r"[\w\-./\\]+\.(?:jpg|jpeg|png|webp|tif|tiff|heic)", re.I)
PLACEMENT_ALWAYS = ("beats.csv", "opening.json", "figures.json", "card_frames.json")


def placement_files(ep):
    """كل ملف بيحط أصول في الحلقة — مش beats.csv بس.

    ep98 بتحط صورها في shots_v2.csv (عمود file) وbeats.csv بتاعها مفيهوش ولا صورة.
    بوابة بتقرا beats.csv بس كانت هتقول «صفر صور» على حلقة فيها ٦ صور.
    """
    out = []
    for f in PLACEMENT_ALWAYS:
        p = os.path.join(ep, f)
        if os.path.exists(p):
            out.append(p)
    for f in sorted(os.listdir(ep)) if os.path.isdir(ep) else []:
        if f.startswith("shots") and f.endswith(".csv"):
            out.append(os.path.join(ep, f))
    return out


CARD_STEM = re.compile(r"^c\d{1,3}$", re.I)
# لواحق مش بتغيّر الصورة: قص · زووم · هاش · نسخة
SUFFIX_RE = re.compile(r"(?:[_-](?:crop|zoom|v\d+|copy)|-[0-9a-f]{8,})$", re.I)

def stem_key(s):
    """اسم الصورة من غير لواحق القص/الزووم/الهاش — عشان صف الترخيص يطابق اللي بيتعرض."""
    t = (s or "").strip().lower()
    prev = None
    while t != prev:
        prev = t
        t = SUFFIX_RE.sub("", t)
    return t
LAST_SKIPPED = {"cards": 0, "files": 0}

def live_images(ep):
    """الصور اللي بتتعرض فعلاً — من ملفات التخطيط، مش من محتوى المجلد.

    الكروت مش صور. `IMG_RE` كان بيمسك `fline/assets/ep88/c01.png` (كارت مرسوم عندنا)
    ويعدّه صورة من نت، فـ`ep88` طلعت «٤١ من ٤٨ مجهولة» وهي ١٠ صور كلهم مرخّصين.
    القاعدة: اسم الكارت `cNN` (زي ما `check_card_map` بيفرض: c07 = كارت السطر ٧) مش صورة.
    """
    files = placement_files(ep)
    if not files:
        return None
    ids = []
    skipped = 0
    for fp in files:
        try:
            txt = open(fp, encoding="utf-8-sig", errors="replace").read()
        except OSError:
            continue
        for m in IMG_RE.findall(txt):
            stem = os.path.splitext(os.path.basename(m.replace("\\", "/")))[0]
            if CARD_STEM.match(stem):
                skipped += 1
                continue
            if stem and stem not in ids:
                ids.append(stem)
    LAST_SKIPPED["cards"] = skipped
    LAST_SKIPPED["files"] = len(files)
    return ids


def main():
    a = sys.argv[1:]
    if not a or a[0].startswith("-"):
        print("الاستخدام: check_attribution.py <ep> [--credits]")
        return 2
    ep = a[0].rstrip("/")
    credits_only = "--credits" in a
    name = os.path.basename(ep)

    ids = live_images(ep)
    if ids is None:
        print("COULD NOT RUN: مفيش beats.csv في %s — مش عارف إيه الصور اللي بتتعرض" % ep)
        return 4
    if not ids:
        print("ملاحظة: %d كارت اتشالوا من العد (الكروت مش صور) · %d ملف تخطيط اتقرا"
              % (LAST_SKIPPED["cards"], LAST_SKIPPED["files"]))
        ex, sha = find_exemption(ep)
        if ex:
            print("-- PASS: %s معفاة ببصمة ملفات التخطيط (%s…) — %s"
                  % (name, (sha or "")[:12], norm(ex.get("reason"))))
            return 0
        # صفر صورة فريدة = مش قادر أحكم (قاعدة ٢٠): ممكن الحلقة كلها كروت، وممكن
        # البوابة تقرا العمود الغلط. الاتنين مش PASS، والفرق بينهم ميتحسمش من هنا.
        print("COULD NOT RUN: صفر صورة فريدة بعد شيل الكروت — مش قادر أحكم على التراخيص. "
              "لو الحلقة كلها كروت، سجّل إعفاء ببصمة الملف في gates/exemptions.csv")
        return 4

    sp, why = licence_file(ep)
    if sp is None:
        print("COULD NOT RUN: %s — ترخيص %d صورة معروضة مش معروف" % (why, len(ids)))
        return 4
    col = "img"
    if why == "COL:file":
        col = "file"
        print("ملاحظة: img_sources.csv بيسمّي العمود `file` مش `img` — البوابة قرت `file`.")
    src = {}
    for r in csv.DictReader(open(sp, encoding="utf-8-sig")):
        k = norm(r.get(col)).lower()
        if col == "file":
            # العمود `file` بيحط الامتداد (.jpg) و`live_images` بيرجّع الاسم من غير امتداد
            k = os.path.splitext(os.path.basename(k.replace("\\", "/")))[0]
        if k:
            src[k] = r
            src.setdefault(stem_key(k), r)

    need = []      # (id, author, license, page)
    unknown = []   # صور معروضة بلا صف مصدر أو ترخيصها مجهول
    for i in ids:
        # القص والزووم مش صور تانية: `X_crop.jpg` هو نفس `X` المرخّص.
        r = src.get(i.lower()) or src.get(stem_key(i))
        if not r:
            unknown.append(i)
            continue
        if is_unknown(r.get("license")):
            unknown.append(i)
            continue
        if requires_attribution(r.get("license")):
            need.append((i, author_key(r.get("author")), norm(r.get("license")),
                         norm(r.get("page"))))

    if credits_only:
        for i, au, lic, page in need:
            print("%s — %s (%s)" % (i, au or "صاحب غير مذكور في sources.csv", lic))
            if page:
                print("   %s" % page)
        if not need:
            print("مفيش صور بتطلب نسبة في %s" % name)
        return 0

    if unknown:
        for i in unknown:
            print("   - %s: بتتعرض في beats.csv وترخيصها مش معروف — مفيش صف ليها أو الترخيص مكتوب مجهول" % i)
        print("FAIL: %d صورة من %d ترخيصها مجهول — مش قانوني تنشر" % (len(unknown), len(ids)))
        return 3

    dp = os.path.join(ep, "description.txt")
    if need and not os.path.exists(dp):
        print("COULD NOT RUN: مفيش description.txt في %s — %d صورة بتطلب نسبة ومفيش وصف يتفحص"
              % (ep, len(need)))
        return 4

    desc = ""
    if os.path.exists(dp):
        desc = open(dp, encoding="utf-8").read()
    dlow = desc.lower()

    missing = []
    for i, au, lic, page in need:
        if not au:
            missing.append((i, None, lic))
            continue
        if au.lower() not in dlow:
            missing.append((i, au, lic))

    # ٤) قسم حقوق الصور في الوصف: كل سطر لازم يكون له اسم وترخيص ولينك.
    # سطر فاضي («-  — unknown — ») بيطلع للناس على يوتيوب باسم صاحب القناة،
    # وقسم حقوق فيه سطر فاضي أسوأ من قسم مش موجود.
    _in = False
    for _l in desc.splitlines():
        _t = _l.strip()
        if _t.startswith("حقوق الصور"):
            _in = True
            continue
        if _in and (_t.startswith("الإفصاح") or _t.startswith("المصادر")):
            _in = False
        if _in and _t.startswith("-"):
            _parts = [x.strip() for x in _t.lstrip("-").split("—")]
            if len(_parts) < 3 or not _parts[0] or not _parts[2].startswith("http") \
                    or _parts[1].lower() in ("", "unknown", "مجهول"):
                print("   - سطر حقوق ناقص في الوصف: %r" % _t[:60])
                missing.append(("-", None, "سطر حقوق ناقص"))

    for i, au, lic in missing:
        if au is None:
            print("   - %s: الترخيص %s بيطلب نسبة، وصاحبها مش مكتوب في sources.csv" % (i, lic))
        else:
            print("   - %s: الترخيص %s بيطلب نسبة، والوصف مش فيه «%s»" % (i, lic, au))
    print("== النسبة: %s — %d صورة معروضة · %d بتطلب نسبة · %d ناقصة"
          % (name, len(ids), len(need), len(missing)))
    if missing:
        print("FAIL: الوصف مش بيسمّي كل المصورين — الحلقة دي مش قانوني تنشر")
        print("   (نص جاهز: python3 gates/check_attribution.py %s --credits)" % ep)
        return 3
    print("-- PASS: كل صورة معروضة ترخيصها معروف، وكل اللي بيطلب نسبة مذكور في الوصف")
    return 0


if __name__ == "__main__":
    sys.exit(main())
