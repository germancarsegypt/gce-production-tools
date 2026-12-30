#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""أسرار وبيانات شخصية — قبل الكوميت، وفي التاريخ كله.

**ليه الأداة دي:** الريبو public. النهاردة دخل ملف فيه **إيميل صاحب القناة**،
والسبب مش إن الفحص ما كانش موجود — الفحص كان موجود (`.githooks/pre-commit`)
وأنا شغّلته و**رميت نتيجته** (`>/dev/null`, `;` بدل `&&`). الفحص اللي نتيجته
بتتجاهل مش فحص.

**الأداة دي بتفصل الحالتين:**
  --staged   الملفات اللي على وشك تدخل (بتتنادى من الـhook)
  --history  كل blob في كل الكوميتات — لأن اللي اتشال من الشجرة بيفضل في التاريخ

**ومابتعرضش القيمة أبدًا** — اسم الملف والسطر ونوع المطابقة وبس. أداة بتطبع
السر على الشاشة بتبقى هي نفسها التسريب.

    python3 tools/secret_scan.py --staged
    python3 tools/secret_scan.py --history
    python3 tools/secret_scan.py --path DIR --allow-pii   # النسخة الاحتياطية الخاصة

**`--allow-pii`:** الإيميل والتليفون بيتطبعوا ومابيوقفوش. السبب إن النسخة الاحتياطية
الخاصة فيها ملفات claims فيها إيميلات مصادر — منعها هناك معناه إن النسخة ماتتعملش.
الافتراضي زي ما هو: الريبو العام بيمنع الاتنين. المفاتيح والتوكنات مابيتعفوش في أي وضع.

كود الخروج: ٠ نضيف · ٣ فيه مطابقة · ٢ استخدام غلط.
"""
import argparse
import os
import re
import subprocess
import sys

# (اسم النوع, النمط). الترتيب مهم: التوكنات الأول عشان تاخد الاسم الصح.
PATTERNS = [
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("OpenAI/Groq key", re.compile(r"gsk_[A-Za-z0-9]{20,}|\bsk-[A-Za-z0-9]{32,}")),
    ("Google key", re.compile(r"AIza[0-9A-Za-z_-]{20,}")),
    ("AWS key", re.compile(r"AKIA[0-9A-Z]{12,}")),
    ("Slack token", re.compile(r"xox[abpsr]-[A-Za-z0-9-]{10,}")),
    ("JWT", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("bearer token", re.compile(r"Bearer\s+[A-Za-z0-9._-]{30,}")),
    ("إيميل", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    # الرقم مايتحسبش تليفون وهو جزء من عدد أكبر: `0.24806201550387597` (نسبة WER)
    # كان بيتقري «تليفون ١٢ رقم بيبدأ بـ2015» لأن الكاشف بياخد أي ١٢ رقم متتالية.
    # الشرط بقى: مش ملزوق في رقم أو عشري (مفيش رقم أو . أو e قبله وبعده) + مقدمة
    # مصرية حقيقية. الإعفاء لملف مش حل — الكاشف الغلط بيمرّي الغلط الحقيقي.
    ("رقم تليفون مصري", re.compile(
        r"(?<![\d.eE])(?:\+20|0020|20|0)1[0125]\d{8}(?![\d.])")),
]

# تحذيرات مش أسرار: مسار محلي بيكشف بنية جهاز، مش بيأذي حد. بيتطبع ومابيوقفش.
SOFT = [
    ("مسار خزنة", re.compile(r"/home/[a-z]+/\.vault")),
    ("مسار مطلق", re.compile(r"/home/[a-z]{3,}/[A-Za-z0-9_.-]+")),
]

# الأنواع اللي `--allow-pii` بيسيبها تعدّي (وتتطبع). أي نوع تاني لسه بيوقف.
PII_KINDS = {"إيميل", "رقم تليفون مصري"}

# توكن ٤٠ حرف: نفس شكل الـmd5. بنطلبه في سياق توكن بس (متغيّر/هيدر)، وإلا كل
# بصمة في الريبو تبقى «سر» — وبوابة بتصرخ على كل حاجة مابتوقفش حاجة.
CTX_TOKEN = re.compile(r"(?i)(token|api[_-]?key|secret|bearer|authorization)[^\n]{0,40}?"
                       r"([A-Za-z0-9_-]{40})")

# استثناءات: عناصر نائبة موثّقة. كل واحد لازم يكون له سبب مكتوب — قايمة استثناءات
# من غير سبب بتبقى ثقب بيتوسّع.
ALLOW = {
    "x-access-token@github.com": "اسم مستخدم git في رابط https، مش إيميل حد",
    "bot@gce.local": "إيميل بوت محلي في الكوميتات",
    "user@example.com": "مثال في توثيق",
    "example.com": "دومين مخصص للأمثلة (RFC 2606)",
    "01234567890": "رقم مثال في claim_check",
    "s_xxx@ssh.lightning.ai": "عنصر نائب في توثيق",
    "s_xxxx@ssh.lightning.ai": "عنصر نائب في توثيق",
}
# عناوين GitHub noreply: مش إيميل حد — دي الطريقة القياسية إن CI يكومّت من غير
# ما يحط عنوان شخصي. `maestro-cycle.yml` استخدم `maestro-bot@users.noreply.github.com`
# فالبوابة وقفت الـCI كله على عنوان مش بتاع حد.
NOREPLY = ("@users.noreply.github.com",)

# ملف الأنماط الشخصية المحلي مش متتبَّع، ومحتواه هو الأنماط نفسها — فحصه
# بيبلّغ عن نفسه كل مرة. الاستثناء لملف مش متتبَّع ومحدّد بالاسم، مش للمحتوى.
SKIP_FILES = {".githooks/pre-commit", "tools/secret_scan.py",
              ".githooks/private-patterns.txt"}
SKIP_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".wav", ".mp3",
            ".zip", ".gz", ".ttf", ".otf", ".ico", ".pdf", ".woff", ".woff2")


def allowed(value):
    low = value.lower()
    if any(low.endswith(suf) for suf in NOREPLY):
        return True
    for k in ALLOW:
        if low == k.lower() or low.endswith("@" + k.lower()):
            return True
    return False


def scan_text(text, label, soft=False, pii=None):
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        for name, rx in (SOFT if soft else PATTERNS):
            for m in rx.finditer(line):
                v = m.group(0)
                if allowed(v):
                    continue
                if pii is not None and name in PII_KINDS:
                    pii.append({"file": label, "line": i, "kind": name})
                    break
                hits.append({"file": label, "line": i, "kind": name,
                             "len": len(v), "head": v[:4]})
                break
        if not soft:
            m = CTX_TOKEN.search(line)
            if m and not allowed(m.group(2)):
                hits.append({"file": label, "line": i, "kind": "توكن ٤٠ حرف في سياق توكن",
                             "len": len(m.group(2)), "head": m.group(2)[:4]})
    return hits


def staged_hits(pii=None):
    files = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
                           capture_output=True, text=True).stdout.split()
    hits = []
    for f in files:
        if f in SKIP_FILES or f.lower().endswith(SKIP_EXT) or not os.path.isfile(f):
            continue
        try:
            hits += scan_text(open(f, encoding="utf-8", errors="replace").read(), f, pii=pii)
        except OSError as e:
            # ملف مش مقروء مش ملف نضيف — ده ملف الفحص ماشافوش.
            hits.append({'kind': 'ملف مش مقروء', 'line': 0, 'text': '%s — %s' % (f, e)})
    return hits


def history_hits(limit=None, pii=None):
    """كل blob في كل الكوميتات — اللي اتشال من الشجرة لسه في التاريخ."""
    out = subprocess.run(["git", "rev-list", "--objects", "--all"],
                         capture_output=True, text=True).stdout
    seen, hits = set(), []
    for line in out.splitlines():
        parts = line.split(" ", 1)
        sha = parts[0]
        path = parts[1] if len(parts) > 1 else ""
        if not path or sha in seen or path in SKIP_FILES:
            continue
        if path.lower().endswith(SKIP_EXT):
            continue
        seen.add(sha)
        if limit and len(seen) > limit:
            break
        data = subprocess.run(["git", "cat-file", "blob", sha], capture_output=True).stdout
        if len(data) > 4_000_000:
            continue
        hits += scan_text(data.decode("utf-8", "replace"), path, pii=pii)
    return hits


def main():
    ap = argparse.ArgumentParser(description="أسرار وبيانات شخصية قبل الكوميت وفي التاريخ")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--staged", action="store_true", help="الملفات المرحّلة (للـhook)")
    g.add_argument("--history", action="store_true", help="كل blob في كل الكوميتات")
    g.add_argument("--path", action="append", help="ملفات أو مجلدات محددة")
    ap.add_argument("--allow-pii", action="store_true",
                    help="النسخة الخاصة: الإيميل/التليفون يتطبعوا ومابيوقفوش (المفاتيح لسه بتوقف)")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    pii = [] if a.allow_pii else None
    if a.staged:
        hits, label = staged_hits(pii), "staged"
    elif a.history:
        hits, label = history_hits(pii=pii), "history"
    else:
        hits = []
        for p in a.path:
            if os.path.isdir(p):
                for dp, dns, fs in os.walk(p):
                    # .git مابيتدفعش، وكل كوميت بيسيب إيميل صاحبه في الـreflog.
                    # فحص بيصرخ ٢٤٥ مرة على حاجة مش في الريبو = فحص بيتجاهله الناس.
                    # __pycache__ فيه نسخة مترجمة من الأداة نفسها، فالأنماط
                    # بتتطابق مع نفسها ويصرخ على ‎.pyc‎ — ده ضجيج مش سر.
                    dns[:] = [d for d in dns if d not in ('.git', '__pycache__')]
                    for f in fs:
                        fp = os.path.join(dp, f)
                        # normpath: `--path .` بيدي `./tools/x` وSKIP_FILES فيها
                        # `tools/x` — المقارنة بالحرف كانت بتخلي الاستثناء مش شغال.
                        if (fp.lower().endswith(SKIP_EXT)
                                or os.path.normpath(fp) in SKIP_FILES):
                            continue
                        hits += scan_text(open(fp, encoding="utf-8", errors="replace").read(), fp, pii=pii)
            elif os.path.isfile(p):
                hits += scan_text(open(p, encoding="utf-8", errors="replace").read(), p, pii=pii)
        label = "path"
    if a.json:
        print(__import__("json").dumps({"mode": label, "hits": hits, "pii_allowed": pii or []},
                                       ensure_ascii=False, indent=1))
    elif hits:
        print("مطابقات: %d (%s)" % (len(hits), label))
        for h in hits[:40]:
            print("  %s:%d  %s (%d حرف، بيبدأ بـ %r…)"
                  % (h["file"], h["line"], h["kind"], h["len"], h["head"]))
        if len(hits) > 40:
            print("  … و%d كمان" % (len(hits) - 40))
    elif not a.quiet:
        print("نضيف (%s): مفيش سر%s" % (label, " (بيانات شخصية مسموحة تحت)" if pii else " ولا بيانات شخصية"))
    if pii:
        print("بيانات شخصية مسموحة في النسخة الخاصة: %d (%s) — مش مفاتيح"
              % (len(pii), ', '.join(sorted({x['kind'] for x in pii}))))
    return 3 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
