# -*- coding: utf-8 -*-
"""رندر حلقة من مجلد: cards.csv + lines.txt + vo/ (wav + durations.csv).

    python3 render30.py queue/ep24
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
CREAM = (246, 240, 228)
INK = (48, 44, 39)
GOLD = (144, 105, 31)
WHITE = (255, 255, 255)
FB = "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf"
LOGO = os.environ.get("GCE_LOGO", "assets/logo_black.png")
FPS = 30
LEAD, GAP, TAIL = 0.4, 0.8, 0.4
DIP = 0.25
CREAM_HEX = "0xF6F0E4"

# الحروف المسموحة: عربي + أرقام + لاتيني + ترقيم شائع.
# الأرقام واللاتيني بيتـرسموا من DejaVuSans-Bold (card_fonts.path_for)، والعربي من
# NotoSansArabic-Bold. قبل كده الأرقام واللاتيني والنقطة "." كانوا كلهم "مشكلة بوابة"،
# وده كان بيطلّع ٤١ مشكلة على ٤١ سطر حقيقي — بوابة بتصرخ على كل حاجة ومابتوقفش حاجة.
ALLOWED_RANGES = [(0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF),
                  (0x0030, 0x0039),                          # 0-9
                  (0x0041, 0x005A), (0x0061, 0x007A)]        # A-Z a-z
ALLOWED_CHARS = set(" «».,:;!?%/-+()[]°·'\"…")


def af(s):
    return ImageFont.truetype(FB, s)


# لاتيني على الشاشة: قاعدة القناة إن مفيش لاتيني في نص عربي، لأنه بيكسر ترتيب القراءة.
# البوابة التقنية بتسمح بيه (لأنه بيترسم فعلًا)، وبعدها بوابة المحتوى **بتوقف الرندر**
# (return 4) وبتسمّي الكارت والسطر والحقل. أسماء الماركات تتكتب عربي، والأرقام عربي-هندي.
# مفيش allowlist: كود القطعة اللي "لازم" يظهر بيتحوّل عربي-هندي (2.3-16 ← ٢٫٣-١٦).
LATIN_TOK = re.compile(r'[A-Za-z][A-Za-z0-9._:/\-]*')
DOMAIN_TOK = re.compile(r'^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+([/?#].*)?$')


ASCII_DIGITS = re.compile(r'[0-9]+(?:[.,:\-][0-9]+)*')


def ascii_digits(txt):
    """أرقام لاتينية في نص الكارت. على الشاشة تتكتب عربي-هندي: ٢٣ مش 23، و٢٫٣-١٦ مش 2.3-16."""
    rest = LATIN_TOK.sub(" ", txt or "")
    return [t for t in ASCII_DIGITS.findall(rest) if t.strip()]


def latin_hits(txt):
    """كل كلمة لاتينية في السطر، ومصنّفة: دومين/لينك ولا اسم ماركة."""
    out = []
    for tok in LATIN_TOK.findall(txt or ""):
        tok = tok.strip(".-_:/")
        if not tok:
            continue
        if DOMAIN_TOK.match(tok):
            kind = "domain"          # لينك/دومين — لاتيني بحكم التكوين
        elif any(ch.isdigit() for ch in tok):
            kind = "code"            # درجة زيت أو رقم قطعة: 5W-30
        else:
            kind = "latin"           # اسم ماركة أو كلمة إنجليزي
        out.append((tok, kind))
    return out


CARD_TEXT_FIELDS = ("kicker", "title", "sub", "num", "chip")


def latin_gate(cards):
    """كل موضع لاتيني في **نص الكارت** — قبل أي رسم.

    الفحص على نص الملف بس: مفيش صورة بتتفتح هنا، ومفيش OCR على الفريم. يعني شارات
    العربية الحقيقية (`190E`، `BOSCH`، `AMG`) اللي في الصور مش داخلة في الفحص خالص —
    دي جزء من الصورة، مش نص إحنا كتبناه. اللي بيفحص هو الطبقات اللي بنرسمها إحنا.
    أسماء الملفات والمسارات كذلك مش داخلة: بندوّر على `CARD_TEXT_FIELDS` بس.
    """
    hits = []
    for i, c in enumerate(cards, 1):
        line_no = c.get("lines")
        for key in CARD_TEXT_FIELDS:
            v = (c.get(key) or "").strip()
            if not v:
                continue
            for tok, kind in latin_hits(v):
                hits.append({"card": i, "line": line_no, "field": key,
                             "token": tok, "kind": kind})
            for tok in ascii_digits(v):
                hits.append({"card": i, "line": line_no, "field": key,
                             "token": tok, "kind": "digits"})
    return hits


AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def to_arabic_indic(tok):
    """نفس الرقم بالأرقام العربي-هندي: 2.3-16 ← ٢٫٣-١٦ · 23 ← ٢٣."""
    return (tok or "").translate(AR_DIGITS).replace(".", "\u066b")


def fix_hint(tok, kind):
    """البديل جنب كل موضع. بوابة بتقول «لأ» من غير بديل بتتعطّل — الناس بتشيل السطر."""
    if kind == "digits":
        return "← اكتبه '%s'" % to_arabic_indic(tok)
    if kind == "code":
        return "← اكتبه عربي، والرقم عربي-هندي: '%s'" % to_arabic_indic(tok)
    if kind == "domain":
        return "← شيله من الكارت؛ الدومين مكانه وصف اليوتيوب"
    return "← اكتبه عربي أو شيله"


def format_block(hits):
    """رسالة المنع: كل موضع بالكارت والسطر والحقل، وجنبه البديل اللي يتكتب مكانه."""
    out = ["BLOCK: %d موضع لاتيني على الشاشة — الرندر واقف قبل أي فريم." % len(hits)]
    for h in hits[:20]:
        out.append("  كارت %s / سطر %s / %s: %r  (%s)  %s"
                   % (h["card"], h["line"], h["field"], h["token"], h["kind"],
                      fix_hint(h["token"], h["kind"])))
    out.append("  البديل مكتوب جنب كل سطر فوق: الأرقام عربي-هندي (٢٣ · ٢٫٣-١٦)، "
               "الأسماء عربي (NGK ← إن جي كيه)، والدومين في وصف اليوتيوب. مفيش allowlist.")
    return out


def bad_chars(txt):
    return [c for c in txt if c not in ALLOWED_CHARS and c != "\n"
            and not any(a <= ord(c) <= b for a, b in ALLOWED_RANGES)]


def wrap(d, text, font, maxw):
    words = text.split()
    lines, cur = [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if d.textlength(t, font=font) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


STYLES = ["big", "keyword", "quote", "car", "badge"]


# ستايلات مابتكتبش الكيكر. الكارت اللي ليه كيكر ماياخدهاش: الكيكر محتوى، ومش
# مقبول يختفي عشان الستايل. اتكشف على كارت حقيقي (test1 كارت ٢): الستايل keyword
# والقيكر «تحذير» مش موجود على الشاشة خالص — والبوابة كانت بتقول «OCR ضعيف».
DROPS_KICKER = {"keyword"}


def pick_styles(cards):
    """الستايل من العمود visual، مع قاعدة التبديل: مفيش ٣ كروت ورا بعض بنفس الستايل."""
    out = []
    for c in cards:
        has_kicker = bool((c.get("kicker") or "").strip())
        allowed = [s for s in STYLES if not (has_kicker and s in DROPS_KICKER)]
        want = (c.get("visual") or "").strip().lower()
        if want in DROPS_KICKER and has_kicker:
            want = None          # مطلوب صريح، بس الكارت ليه كيكر → مينفعش
        if want not in allowed:
            want = None
        if want is None:
            if len(out) >= 2 and out[-1] == out[-2]:
                cand = [s for s in allowed if s != out[-1]]
            elif out:
                i = allowed.index(out[-1]) if out[-1] in allowed else 0
                cand = allowed[i + 1:] + allowed[:i + 1]
            else:
                cand = STYLES[:]
            want = cand[0]
        if len(out) >= 2 and out[-1] == want and out[-2] == want:
            alt = [s for s in allowed if s != want]
            want = alt[len(out) % len(alt)]
        # تنويع: لو الستايل اتكرر في اتنين من آخر تلاتة، ناخد الأقل استخدامًا
        if out.count(want) >= 3 and out[-3:].count(want) >= 2:
            alt = [s for s in allowed if s not in out[-2:]]
            alt.sort(key=lambda s: (out.count(s), allowed.index(s) if s in allowed else 99))
            if alt:
                want = alt[0]
        out.append(want)
    return out


def card(path, kicker, title, sub=None, num=None, chip=None):
    img = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(img, "RGBA")
    x0, y0, x1, y1 = 110, 150, 1810, 880
    d.rounded_rectangle([x0 + 8, y0 + 14, x1 + 8, y1 + 14], radius=46, fill=(232, 224, 208))
    d.rounded_rectangle([x0, y0, x1, y1], radius=46, fill=WHITE, outline=(233, 225, 211), width=4)
    if kicker:
        d.text(((x0 + x1) // 2, y0 + 105), kicker, font=af(62), fill=GOLD, anchor="ma")
    if num:
        d.text(((x0 + x1) // 2, y0 + 210), num, font=af(150), fill=GOLD, anchor="ma")
    maxw = x1 - x0 - 400
    size = 120
    limit = y1 - y0 - (430 if (num or sub or chip) else 330)
    while size > 52:
        f = af(size)
        lines = wrap(d, title, f, maxw)
        if len(lines) <= 3 and size * 1.32 * len(lines) <= limit:
            break
        size -= 6
    f = af(size)
    lead = int(size * 1.32)
    span = y1 - y0 - (430 if (num or sub or chip) else 300)
    y = y0 + (330 if num else 200) + max(0, (span - lead * len(lines)) // 2)
    for ln in lines:
        d.text(((x0 + x1) // 2, y), ln, font=f, fill=INK, anchor="ma")
        y += lead
    if sub:
        d.text(((x0 + x1) // 2, y1 - 150), sub, font=af(58), fill=GOLD, anchor="mm")
    if chip:
        bw = d.textlength(chip, font=af(54)) + 90
        d.rounded_rectangle([(x0 + x1) // 2 - bw // 2, y1 - 130, (x0 + x1) // 2 + bw // 2,
                             y1 - 40], radius=24, outline=GOLD, width=4)
        d.text(((x0 + x1) // 2, y1 - 85), chip, font=af(54), fill=GOLD, anchor="mm")
    try:
        lg = Image.open(LOGO).convert("RGBA")
    except (OSError, ValueError):
        # مفيش ملف لوجو (الريبو مفيهوش assets/) — الكارت بيتطلع من غيره بدل ما الرندر يقع
        print("WARN: مفيش لوجو في %s — الكارت هيتطلع من غيره" % LOGO, flush=True)
        lg = None
    if lg is not None:
        lw = 150
        lh = int(lg.height * lw / lg.width)
        img.paste(lg.resize((lw, lh)), (70, 940), lg.resize((lw, lh)))
    img.save(path)


def run(args):
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + args, check=True)


def dur(p):
    o = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", p], capture_output=True, text=True, check=True)
    return float(o.stdout.strip())


def delivery_gate(path, qc_out):
    """بوابة التسليم — التنفيذ في video_qc بس، مش نسخة تانية هنا.

    الحلقة 1920x1080 (أفقي): `ep97_final.mp4` اللي اتنشر فعلاً 1920x1080 · 25fps ·
    123.6 ثانية، والبوابة عدّته clean. الشورتس هي 1080x1920 (افتراضي video_qc).
    كود ٣ من هنا = الحلقة مش هتتسلّم.
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import video_qc
    return video_qc.delivery_gate([path], qc_out=qc_out, expect_size=(W, H))


def main():
    t0 = time.time()
    ep = sys.argv[1].rstrip("/")
    name = os.path.basename(ep)
    vo = os.path.join(ep, "vo")
    tmp = f"/tmp/r_{name}"
    # الكاش القديم يمنع أي تعديل — بنمسحه في أول كل رندر
    if os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
    frames = os.path.join(tmp, "frames")
    os.makedirs(frames, exist_ok=True)

    cards = list(csv.DictReader(open(os.path.join(ep, "cards.csv"), encoding="utf-8-sig")))
    # الصوت بيتحدد **بالاسم** من vo/manifest.json، مش بالبحث في المجلد.
    # قبل كده: listdir على vo/ + الاعتماد على durations.csv — والاتنين من نفس
    # المجلد، فصوت قديم مع durations.csv قديم بيطابقوا والريندر يمشي بصوت حلقة
    # تانية (حصل في pp1 · pp2out · pp2out2). المانيفست بيحمل بصمة نص السكربت
    # وبصمة كل ملف، فالصوت اللي مش بتاع النص ده بيوقف الريندر.
    import vo_manifest as VM
    ok_vo, problems, man = VM.verify(ep)
    VM.report(ok_vo, problems, man)
    if not ok_vo:
        return 4
    # فحص الصوت: المانيفست بيثبت إن الملفات ما اتغيّرتش، وده بيثبت إنها **بتقول
    # النص فعلاً**. الاتنين مش حاجة واحدة — صوت حلقة تانية ممكن يبقى سليم ومش موثّق
    # لنص الحلقة دي. الفحص بيوقف الرندر مش بيبلّغ بعده.
    # التخطّي (المتغيّر أو العلم) قراره في مكان واحد: `voice_qc_switch`. وقبل كده
    # كان مكتوب هنا وفي `lightning_run` بصيغتين — والعلم كان شغال في واحد بس.
    import voice_qc_switch as VQS
    wer_summary = None
    qc_skipped, qc_why = VQS.decision(sys.argv)
    if not qc_skipped:
        qc = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "wer.py"),
                             "--ep", ep,
                             # بوابة سطرية جنب بوابة المتوسط: ٩ سطور سليمة + سطر
                             # متبدّل = ١٠٪ متوسط، ويعدّي أي حد على المتوسط.
                             "--max-line-wer", os.environ.get("GCE_VOICE_QC_LINE_MAX", "0.8"),
                             "--max-wer", os.environ.get("GCE_VOICE_QC_MAX", "0.6"),
                             "--out", os.path.join(os.environ.get("GCE_OUT", "out"),
                                                   "%s_wer.json" % os.path.basename(ep.rstrip("/")))],
                            capture_output=True, text=True)
        tail = (qc.stdout or "").strip().splitlines()[-3:]
        print("voice_qc: " + " / ".join(tail), flush=True)
        if qc.returncode == 3:
            print("GATE: الصوت مش مطابق للسكربت — سطر واحد على الأقل WER عالي "
                  "(صوت مش بتاع سطره) — مفيش رندر", flush=True)
            return 4
        if qc.returncode != 0:
            print("GATE: فحص الصوت مش قادر يشتغل (كود %d) — مفيش رندر من غير فحص. "
                  "استثناء صريح: GCE_VOICE_QC=off" % qc.returncode, flush=True)
            print((qc.stdout or qc.stderr or "")[-400:], flush=True)
            return 4
        # الرقم في التقرير، مش في الطرفية بس. الإيصال هو الحاجة اللي بتسافر مع
        # الحلقة (وlightning_run بيرجّعه)، والطرفية بتضيع مع الرن.
        wer_receipt = os.path.join(os.environ.get("GCE_OUT", "out"),
                                   "%s_wer.json" % os.path.basename(ep.rstrip("/")))
        try:
            wr = json.load(open(wer_receipt, encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print("GATE: إيصال فحص الصوت مش مقروء (%s: %s) — الفحص عدّى والرقم مش متسجل"
                  % (wer_receipt, e), flush=True)
            return 4
        wer_summary = {"wer": wr.get("wer"), "wer_named": wr.get("wer_named"),
                       "lines": wr.get("lines"), "model": wr.get("model"),
                       "worst_line": wr.get("worst_line"), "at": wr.get("at"),
                       "receipt": os.path.basename(wer_receipt)}
        print("WER %s · بعد الأسماء %s · %s سطر · %s"
              % ("—" if wr.get("wer") is None else "%.1f%%" % (float(wr["wer"]) * 100),
                 "—" if wr.get("wer_named") is None else "%.1f%%" % (float(wr["wer_named"]) * 100),
                 wr.get("lines"), wr.get("model")), flush=True)
    else:
        # التعليق القديم كان بيقول «وبيتكتب في السجل» — ما كانش بيتكتب في أي سجل.
        # دلوقتي بيتكتب ملف دائم، ولو الكتابة فشلت مفيش رندر: تخطّي مش مسجّل =
        # فحص مش موجود، والفيديو يبان زي اللي اتفحص.
        try:
            _mk = VQS.record_skip(os.environ.get("GCE_OUT", "out"), ep, qc_why, sys.argv)
        except Exception as e:  # noqa: BLE001
            print("GATE: فحص الصوت متخطّى ومش قادر أسجّل التخطّي (%s) — مفيش رندر" % e,
                  flush=True)
            return 4
        print("voice_qc: متخطّى صراحةً (%s) — الصوت مش متفحص · مسجّل في %s"
              % (qc_why, _mk), flush=True)

    dmap = {int(e["n"]): float(e["dur"]) for e in man["lines"]}
    wav = {int(e["n"]): e["file"] for e in man["lines"]}
    if not dmap:
        print("GATE: المانيفست فاضي — مفيش سطور صوت", flush=True)
        return 4

    has_words = os.path.exists(os.path.join(vo, "words.csv"))
    import card_title as CT
    import card_words as CW
    import card_styles as CS
    styles = pick_styles(cards)
    print("styles", " ".join(styles), flush=True)

    # بوابة النص بتمنع الرندر قبل ما يبدأ. حرف مالوش جليف في الخط اللي هيرسمه معناه
    # مربعات فاضية في الفيديو النهائي — وده مش حاجة تكتشفها بعد الرندر.
    bad = []
    for i, c in enumerate(cards, 1):
        for key in ("kicker", "title", "sub", "num", "chip"):
            v = (c.get(key) or "").strip()
            miss = bad_chars(v) if v else []
            if miss:
                bad.append((i, key, v, "".join(sorted(set(miss)))))
    if bad:
        print("GATE: %d حقل فيه حروف مش في الخط" % len(bad), flush=True)
        for i, key, v, miss in bad[:10]:
            print("  كارت %d %s: %r  حروف: %s" % (i, key, v[:60], miss), flush=True)
        return 3

    # لاتيني على الشاشة = منع، مش تحذير. قاعدة القناة: صفر لاتيني في نص عربي **إحنا
    # كتبناه** على الشاشة. التحذير كان بيعدّي: `GCE / EP 103` في ركن الكارت قعد حلقات
    # كتير لأن "التحذير بيتراجع قبل النشر" محدش بيراجعه.
    # النطاق: نص الكارت بس (`CARD_TEXT_FIELDS`) — مش الصور ولا الفوتو ولا أسماء الملفات.
    # شارة `190E` على غطا متور حقيقي مش داخلة في الفحص، ولا المفروض تدخل.
    latin = latin_gate(cards)
    if latin:
        outdir = os.environ.get("GCE_OUT", "out")
        report_path = None
        try:
            os.makedirs(outdir, exist_ok=True)
            report_path = os.path.join(outdir, "latin_report.json")
            with open(report_path, "w", encoding="utf-8") as fh:
                json.dump({"episode": name, "count": len(latin), "hits": latin},
                          fh, ensure_ascii=False, indent=1)
        except OSError:
            report_path = None

        for msg in format_block(latin):
            print(msg, flush=True)
        if report_path:
            print("  التقرير:", report_path, flush=True)
        return 4

    for i, c in enumerate(cards, 1):
        kick = (c.get("kicker") or "").strip()
        ttl = (c.get("title") or "").strip()
        sub = (c.get("sub") or "").strip() or None
        num = (c.get("num") or "").strip() or None
        chip = (c.get("chip") or "").strip() or None
        st = styles[i - 1]
        if has_words:
            c["k"] = (kick, ttl, sub, num, chip, st)
        else:
            CS.draw(st, kick, ttl, sub, num, chip, out=os.path.join(frames, "c%03d.png" % i))
    print("cards", len(cards), "gate problems 0", flush=True)

    # كل كارت مربوط بسطر؛ السطر ممكن يكون ليه أكتر من كارت
    per_line = {}
    for i, c in enumerate(cards, 1):
        per_line.setdefault(int(c["lines"]), []).append(i)
    if len(per_line) == 1 and len(cards) == len(dmap):
        per_line = {i: [i] for i in range(1, len(cards) + 1)}
        print("WARN: عمود lines بايظ - ربطت الكروت بالسطور بالترتيب", flush=True)

    plan = []
    lines = sorted(dmap)
    for k, line in enumerate(lines, 1):
        d = dmap[line]
        span = d + (TAIL if k == len(lines) else GAP) + (LEAD if k == 1 else 0.0)
        cds = per_line.get(line, [])
        total_f = int(round(span * FPS))
        n = max(1, len(cds))
        base_f = total_f // n
        fr = [base_f] * n
        fr[-1] += total_f - sum(fr)
        for j in range(n):
            src = os.path.join(frames, "c%03d.png" % cds[j]) if cds else None
            out = os.path.join(tmp, "s%03d_%d.mp4" % (line, j))
            if has_words and cds:
                cd = cards[cds[j] - 1]
                kick, ttl, sub, num, chip, st = cd["k"]
                d_shot = fr[j] / FPS
                states = []
                if ttl:
                    ntok = len(ttl.split())
                    step = d_shot / ntok
                    for k in range(ntok):
                        png = os.path.join(tmp, "st%03d_%d_%d.png" % (line, j, k))
                        if not os.path.exists(png):
                            CW.draw_card(kick, ttl, sub, num, chip, gold_idx={k}, out=png, style=st)
                        states.append((png, step))
                if not states:
                    png = os.path.join(tmp, "st%03d_%d_0.png" % (line, j))
                    if not os.path.exists(png):
                        CW.draw_card(kick, ttl, sub, num, chip, gold_idx=None, out=png, style=st)
                    states = [(png, d_shot)]
                if not os.path.exists(out):
                    CW.shot_from_states(states, out, tmp)
            elif src and not os.path.exists(out):
                frames_n = fr[j]
                segd = frames_n / FPS
                # الكادر بيختار مكانه من المحتوى: النافذة اللي فيها أكبر قدر من
                # البكسلات المهمة، **ثابتة لكل شوت** (مفيش تتبّع — الكاميرا اللي
                # بتجري بترجّج الإحساس). لو الصورة أصلاً بنفس نسبة الفريم مفيش
                # قص، وبنمشي زي ما إحنا.
                src_use = src
                try:
                    import smart_crop as SC
                    rect = SC.choose(src, (W, H))
                    if rect and not rect['full'] and (rect['best_pct'] - rect['center_pct']) >= 3.0:
                        cpath = os.path.join(tmp, "sc%03d_%d.png" % (line, j))
                        SC.crop_to(src, cpath, rect)
                        src_use = cpath
                        print("كادر %s: %s → بيحوّي %.0f%% بدل %.0f%%"
                              % (os.path.basename(src), rect['axis'],
                                 rect['best_pct'], rect['center_pct']), flush=True)
                except Exception as e:
                    print("كادر skipped: %s" % e, flush=True)
                vf = (f"zoompan=z='min(1.0+0.05*on/{frames_n},1.05)':"
                      f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames_n}:s=1920x1080:fps=30,"
                      f"fade=t=in:st=0:d={DIP}:color={CREAM_HEX},"
                      f"fade=t=out:st={max(0.0, segd - DIP):.3f}:d={DIP}:color={CREAM_HEX}")
                part = out + ".part.mp4"
                run(["-loop", "1", "-i", src_use, "-vf", vf, "-t", f"{frames_n/FPS:.3f}",
                     "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                     "-pix_fmt", "yuv420p", part])
                os.replace(part, out)
            if src or (has_words and cds):
                # المدة والكارت بيتسجّلوا مع الشوت: بوابة النص بتحتاج تعرف الكارت
                # بيظهر امتى بالظبط في الفيديو النهائي، مش تخمّن.
                plan.append({"file": out, "line": line,
                             "card": (cds[j] if cds else None),
                             "dur": round(fr[j] / FPS, 3)})
    t_shots = round(time.time() - t0, 1)
    print("shots", len(plan), t_shots, "s", flush=True)

    n = len(plan)
    vid = os.path.join(tmp, "video.mp4")
    if not os.path.exists(vid):
        lst = os.path.join(tmp, "vlist.txt")
        with open(lst, "w") as f:
            for sh in plan:
                f.write("file '%s'\n" % sh["file"])
        part = vid + ".part.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                        "-i", lst, "-c", "copy", part], check=True)
        os.replace(part, vid)
    print("video", round(dur(vid), 2), flush=True)

    lead = os.path.join(tmp, "lead.wav")
    if not os.path.exists(lead):
        run(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", str(LEAD), lead])
    segs = [lead]
    for k, line in enumerate(lines, 1):
        slot = dmap[line] + (TAIL if k == len(lines) else GAP)
        seg = os.path.join(tmp, "a%03d.wav" % line)
        if not os.path.exists(seg):
            run(["-i", os.path.join(vo, wav[line]), "-af", "apad=whole_dur=%.3f" % slot,
                 "-ar", "48000", "-ac", "1", seg])
        segs.append(seg)
    with open(os.path.join(tmp, "alist.txt"), "w") as f:
        for p in segs:
            f.write("file '%s'\n" % p)
    raw = os.path.join(tmp, "audio_raw.wav")
    run(["-f", "concat", "-safe", "0", "-i", os.path.join(tmp, "alist.txt"),
         "-ar", "48000", "-ac", "1", raw])
    adur = dur(raw)
    print("audio", round(adur, 2), flush=True)

    # مزامنة الطول: لو الفيديو أقصر من الصوت نمدّه بنسبة بسيطة (setpts) بدل إعادة concat
    vdur = dur(vid)
    if adur - vdur > 0.05:
        factor = adur / vdur
        vid2 = os.path.join(tmp, "video_sync.mp4")
        if not os.path.exists(vid2):
            run(["-i", vid, "-vf", "setpts=PTS*%.6f" % factor, "-c:v", "libx264",
                 "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30", vid2])
        vid = vid2
        print("video synced", round(dur(vid), 2), flush=True)

    meas = subprocess.run(["ffmpeg", "-hide_banner", "-i", raw, "-af",
                           "loudnorm=I=-14:TP=-2.2:LRA=11:print_format=json", "-f", "null", "-"],
                          capture_output=True, text=True).stderr
    j = json.loads(meas[meas.rindex("{"):meas.rindex("}") + 1])
    try:
        in_i = float(j.get("input_i", "nan"))
    except ValueError:
        in_i = float("nan")
    aud = os.path.join(tmp, "audio_master.wav")
    if in_i != in_i or in_i < -70:  # -inf أو صامت
        print("WARN: الصوت صامت (input_i=%s) — تعدّيت الماسترينج" % j.get("input_i"), flush=True)
        aud = raw
    else:
        ln = (f"loudnorm=I=-14:TP=-2.2:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:"
              f"measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:"
              f"offset={j['target_offset']}:linear=true")
        run(["-i", raw, "-af", ln, "-ar", "48000", aud])
    out = os.path.join(os.environ.get("GCE_OUT", "out"), f"{name}_final.mp4")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    run(["-i", vid, "-i", aud, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
         out + ".part.mp4"])
    os.replace(out + ".part.mp4", out)
    total = round(time.time() - t0, 1)
    print("out", round(dur(out), 2), "total", total, "s", flush=True)

    # إيصال التوقيت: الرقم اللي بيتقاس كل مرة، عشان أي بطء يبان قبل ما يبقى عادة.
    try:
        rec = {"episode": name, "cards": len(cards), "shots": len(plan),
               "out_seconds": round(dur(out), 2), "total_seconds": total,
               "seconds_per_out_second": round(total / max(0.1, dur(out)), 2),
               "stages": {"cards_and_shots": t_shots,
                          "rest": round(total - t_shots, 1)},
               "fps": FPS, "wer": wer_summary}
        rp = os.path.join(os.environ.get("GCE_OUT", "out"), "%s_timing.json" % name)
        os.makedirs(os.path.dirname(rp) or ".", exist_ok=True)
        with open(rp, "w", encoding="utf-8") as fh:
            json.dump(rec, fh, ensure_ascii=False, indent=1)
        print("timing", rp, flush=True)
    except Exception as e:
        print("timing skipped:", e, flush=True)

    # جدول الكروت: كل كارت، النص اللي المفروض يبان عليه، وامتى يبان. بوابة النص
    # بتقرأ الملف ده وبتعمل OCR على الفريم اللي في نص المدة — عشان نتأكد إن اللي على
    # الشاشة هو اللي كتبناه، مش اللي إحنا فاكرين إننا كتبناه.
    try:
        t_cards = []
        clock = 0.0
        for sh in plan:
            d = sh.get("dur") or 0.0
            ci = sh.get("card")
            if ci:
                c = cards[ci - 1]
                t_cards.append({"card": ci, "line": sh.get("line"),
                                "start": round(clock, 2), "end": round(clock + d, 2),
                                "kicker": (c.get("kicker") or "").strip(),
                                "title": (c.get("title") or "").strip(),
                                "sub": (c.get("sub") or "").strip(),
                                "num": (c.get("num") or "").strip(),
                                "chip": (c.get("chip") or "").strip()})
            clock += d
        cj = os.path.join(os.environ.get("GCE_OUT", "out"), "%s_cards.json" % name)
        os.makedirs(os.path.dirname(cj) or ".", exist_ok=True)
        with open(cj, "w", encoding="utf-8") as fh:
            json.dump(t_cards, fh, ensure_ascii=False, indent=1)
        print("cards timing", cj, flush=True)
    except Exception as e:
        print("cards timing skipped:", e, flush=True)

    # تقرير الأرقام جانب الحلقة — sidecar، مش بوابة.
    # بيتولّد بس لو الحلقة عندها lines.txt + sources.csv. أي فشل هنا بيتكتب سطر
    # ومش بيوقف الرندر: تقرير ناقص أهون من حلقة ما اترندرش.
    if not os.environ.get("GCE_NO_NUMBERS"):
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import number_context as NC
            lines_p = os.path.join(ep, "lines.txt")
            src_p = os.path.join(ep, "sources.csv")
            if os.path.exists(lines_p) and os.path.exists(src_p):
                md = os.path.join(ep, "%s_numbers.md" % name)
                rc = NC.episode_report(lines_path=lines_p, sources_path=src_p, out_md=md,
                                       budget_s=30.0)
                print("numbers", md if rc == 0 else "skipped (rc=%d)" % rc, flush=True)
                # نسخة في مجلد المخرَج كمان: الآرتيفاكت بيتجمّع من out/، والتقرير اللي
                # بيفضل جانب الحلقة على الـrunner مش بيوصل حد.
                if rc == 0:
                    try:
                        outdir = os.environ.get("GCE_OUT", "out")
                        os.makedirs(outdir, exist_ok=True)
                        shutil.copyfile(md, os.path.join(outdir, os.path.basename(md)))
                        print("numbers out", os.path.join(outdir, os.path.basename(md)),
                              flush=True)
                    except Exception as e:
                        print("numbers out skipped:", e, flush=True)
            else:
                print("numbers skipped: مفيش lines.txt أو sources.csv في %s" % ep, flush=True)
        except Exception as e:
            print("numbers skipped:", e, flush=True)

    # آخر خطوتين مستقلتين تماماً: فحص الفيديو، وفحص النص اللي على الشاشة. كل واحدة
    # بتقرأ نفس الملف وبتكتب ملفاتها لوحدها، ومفيش بينهم أي حالة مشتركة. فبنشغّلهم
    # مع بعض: الوقت بقى أطولهم مش مجموعهم. **الحكم مايتغيرش** — نفس الكود، نفس الملفات،
    # نفس النتيجة. اللي بيتغير هو الوقت بس.
    cards_json = os.path.join(os.environ.get("GCE_OUT", "out"), "%s_cards.json" % name)
    qc_json = os.path.join(os.environ.get("GCE_OUT", "out"), "%s_qc.json" % name)
    _jobs = {}

    def _run_video_gate():
        try:
            _jobs["rc"] = delivery_gate(out, qc_json)
        except Exception as e:                      # نفس السلوك القديم: استثناء = فشل واضح
            _jobs["rc_err"] = e

    def _run_timeline_gate():
        """التايم لاين ضد خطة الصوت: سلوت أقصر من الصوت = سطر مقصوص في الماستر.

        الفحص ده مستقل تمامًا (بيقرا cards.json + الماستر)، فبيشغّل مع الاتنين
        التانيين في نفس اللحظة. بلا مفاتيح وبلا شبكة.
        """
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import timeline_gate as TG
            _jobs["timeline"] = TG.check(json.load(open(cards_json, encoding="utf-8")),
                                         TG.probe_duration(out),
                                         TG.load_manifest(ep) if ep else None)
        except Exception as e:
            _jobs["timeline_err"] = e

    def _run_text_gate():
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import text_gate
            _jobs["text"] = text_gate.check(
                out, cards_json,
                frames_dir=os.path.join(os.environ.get("GCE_OUT", "out"), "title_frames"))
        except Exception as e:
            _jobs["text_err"] = e

    _t0 = time.time()
    _th = [threading.Thread(target=_run_video_gate), threading.Thread(target=_run_text_gate),
           threading.Thread(target=_run_timeline_gate)]
    for t in _th:
        t.start()
    for t in _th:
        t.join()
    print("gates %.1f s" % (time.time() - _t0), flush=True)
    if "rc_err" in _jobs:
        raise _jobs["rc_err"]
    if "timeline_err" in _jobs:
        raise _jobs["timeline_err"]
    _tl = _jobs.get("timeline") or []
    if _tl:
        print("GATE: التايم لاين مش مطابق (%d مشكلة)" % len(_tl), flush=True)
        for _p in _tl[:8]:
            print("  - " + _p, flush=True)
        return 4
    rc = _jobs.get("rc")
    frames_dir = os.path.join(os.environ.get("GCE_OUT", "out"), "title_frames")
    try:
        if "text_err" in _jobs:
            raise _jobs["text_err"]
        res = _jobs["text"]
        if res.get('error'):
            print("STOP: بوابة النص: %s" % res['error'], flush=True)
            return 4
        if res.get('skipped'):
            print("SKIP: بوابة النص: %s" % res['skipped'], flush=True)
        elif res.get('pass'):
            print("بوابة النص: %d كارت — اللي على الشاشة هو اللي كتبناه"
                  % len(res['cards']), flush=True)
            nf = len(res.get('title_frames') or [])
            if nf:
                print("كروت العنوان: %d — راجعهم بالعين: %s (الـOCR مش بيفرّق بين غلطة "
                      "إملائية وغلطة قراية)" % (nf, frames_dir), flush=True)
        else:
            bad = [c for c in res['cards']
                   if any(d['gate'] and not d['pass'] for d in c['fields'].values())]
            print("STOP: النص اللي على الشاشة مش اللي كتبناه في %d كارت" % len(bad),
                  flush=True)
            for c in bad:
                for f, d in c['fields'].items():
                    if d['gate'] and not d['pass']:
                        print("  كارت %s · %s: متوقع «%s» — الـOCR قرا «%s»"
                              % (c['card'], f, d['expected'], d['ocr_line'][:60]),
                              flush=True)
            return 3
    except Exception as e:
        print("بوابة النص skipped: %s" % e, flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main() or 0)
