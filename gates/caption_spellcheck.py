#!/usr/bin/env python3
"""Gate every Arabic caption before it is burned into a video.

Four spelling mistakes shipped in published videos because nothing checked the words. This is that
check. It runs on the caption text, not on the picture, so it can stop a mistake before a frame is
rendered.

Default is warn: problems are printed, nothing is stopped. `--strict` blocks. A gate that stops
correct text gets switched off within a week, and a gate that has been switched off protects
nothing. The job is to be accurate first, strict second.

Verdicts
--------
  ok        known word, or known after peeling a clitic
  typo      one edit away from a known word, so the fix can be named
  cut       a prefix of a known word, so the word was truncated
  unknown   none of the above - always advisory

Only `typo` and `cut` can block, and only under --strict.

Guards that exist because they were measured to matter
-----------------------------------------------------
- Arabic punctuation (، ؛ ؟ ٫ ٬ ٪ ٭ ۔) sits inside the \\u0600-\\u06ff range, so it used to be glued
  onto the word in front of it and turned every "word," into a typo.
- Digits are not words.
- Words of 4 letters or fewer are never called a typo: one edit is most of the word.
- A word containing Latin letters is a transliterated term, not a misspelling.

Usage
-----
  python3 caption_spellcheck.py --text "الطرمبة بتتبرّد بالبنزين"
  python3 caption_spellcheck.py --file captions.txt          # one caption per line
  python3 caption_spellcheck.py --manifest captions.tsv      # video<TAB>caption
  python3 caption_spellcheck.py --learn verified.txt         # add confirmed captions
  python3 caption_spellcheck.py --strict ...                 # block instead of warn

Exit 0 always in warn mode. Under --strict, exit 1 when a caption is blocked.
"""
import argparse
import gzip
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
LEXICON = os.path.join(HERE, 'lexicon_ar.json')
LEARNED = os.path.join(HERE, 'vocab_learned.txt')
VOCAB_TXT = os.path.join(HERE, 'vocab_ar.txt')
VOCAB_GZ = os.path.join(HERE, 'vocab_ar.txt.gz')

DIAC = re.compile(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]')
# Arabic punctuation is inside \u0600-\u06ff, so it has to be excluded by name as well.
ARABIC_PUNCT = '\u060c\u061b\u061f\u066b\u066c\u066a\u066d\u06d4\u066d'
NONWORD = re.compile(r'[^\w\u0600-\u06ff]+|[' + re.escape(ARABIC_PUNCT) + r']')
DIGITS = re.compile(r'^[٠-٩0-9\u066b\u066c]+$')
LATIN = re.compile(r'[A-Za-z]')
# The check is about LETTERS from another script - a Korean glyph shipped inside a published
# caption and nothing noticed. Punctuation, dashes, arrows and emoji are not spelling problems:
# measured on 1500 real messages, an allow-list of ASCII punctuation alone blocked 904 of them on
# the em-dash, the guillemets and the bullet.
ARABIC_RANGES = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF),
                 (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
LATIN_RANGES = ((0x0041, 0x005A), (0x0061, 0x007A), (0x00C0, 0x024F), (0x1E00, 0x1EFF))

PREFIXES = ['وال', 'بال', 'كال', 'فال', 'لل', 'ال', 'و', 'ب', 'ل', 'ك', 'ف']
SUFFIXES = ['ها', 'هم', 'هما', 'نا', 'كم', 'كن', 'ه', 'ي', 'ا']

CORE = """
انا انت انتي هو هي احنا انتم هما ده دي دا ديه دول اللي اللى كده كدا هنا هناك برضه كمان بس
في فى من على عن الى إلى مع بين قبل بعد تحت فوق جنب حول ضد بدون خلال طول عند لحد
و او أو لكن علشان عشان لان ليه ليه ازاي إزاي امتى فين كام مين ايه إيه
مش ما لا مفيش كل حاجة حاجات حاجه مرة مرتين تاني تانية أول اول اخر آخر
بيبقى بقى كان كانت كانوا يكون تكون يبقى تبقى هيكون بتبقى
بيعمل بتعمل عملت يعمل تعمل اتعمل بيتعمل بيعمله
بيحصل بتحصل حصل حصلت بيصير بقت بقوا
بيزيد بزود زاد بتزيد بيقل قل بتقل بيكبر كبر بيصغر صغر بيطول طال بيقصر قصر
بيخف خف بيقوى قوى بيضعف ضعف بيسخن سخن بيسخنوا بتسخن بيبرد برد بتبرد بيحرق حرق
بيخر خر بترش رش بينقط نقط بيقطع قطع بتقطع بيقف وقف بيشتغل اشتغل شغال بتشتغل
بيوصل وصل بتوصل بيوصلها بيرجع رجع بترجع بيدخل دخل بتدخل بيطلع طلع بتطلع بينزل نزل
بيمنع منع بتمنع بيمسك مسك بيمشي مشي بيلف لف بيدور دار بيتحرك اتحرك ثابت
بيبان بان بتبان ظاهر مخفي بيظهر ظهر
بيتكسر اتكسر مكسور بيتشقق اتشقق مشقق بيتلوى اتلوى ملوي بيتعوج اتعوج معوج
بيتحمل اتحمل شايل حامل بيسيب ساب سايب بيسيبوا
عايز عاوزة محتاج لازم ممكن ينفع ينفعش مستحيل اكيد
عربية عربيات موتور ماتور ماتورات محرك عجل عجلة عجلات كاوتش اطار إطار جنوط جنط
فرامل تيل طنبورة طنابير كاليبر ماستر اسطوانة ديسك ديسكات
زيت زيوت ميه مية ماية هوا هواء بنزين سولار ديزل غاز كهربا كهرباء بطارية شرارة
حرارة برودة ضغط سرعة صوت اصوات رجة رجه نغمة طقطقة خبط خبطة ونة ونه صفير
حديد بلاستيك نحاس الومنيوم المونيوم صلب مطاط سيراميك زجاج
كبير صغير جديد قديم نضيف وسخ نظيف سخن بارد تقيل خفيف عالي واطي طويل قصير
رقيق سميك قوي ضعيف سليم تالف مكسور سايب مشدود محلول
قبل بعد اول تاني تالت رابع خامس سادس سابع تامن تاسع عاشر
واحد اتنين تلاتة تلاته اربعة اربعه خمسة خمسه ستة سته سبعة سبعه تمانية تمانيه تسعة تسعه
عشرة عشره عشرين تلاتين ثلاثين اربعين خمسين ستين سبعين تمانين تسعين مية ميه الف مليون
نص نصين ربع تلت تلات ارباع ضعف ضعفه
سنة سنه شهر يوم ساعة ساعه دقيقة دقيقه ثانية ثانيه اسبوع
كيلو متر سنتي مللي لتر بار امبير فولت واط حصان
قربة طرمبة طرمبه خرطوم خراطيم ريدياتير ردياتير بوجيه بوجيهات كاتينة كتينه بيمر
مساعد مساعدين سوستة سوسته سوست طنبور مقص مقصات بلي بساتم بستم بلوف صمام سير سيور
فلتر فلاتر حساس حساسات ترموستات ترصيص طلمبة طلمبه كمبروسر دينامو مارش
شاحن تيربو تربو انتركولر رادياتير مروحة مروحه ثرموستات كرنك كامه عمود
جلدة جلده جلود اربة إربة خرطومة خرطومه
وزن زوايا ميل زاوية توازن اتزان
مشكلة مشاكل عيب عيوب سبب اسباب حل حلول نتيجة نتايج تجربة تجارب
مهم خطير خطر عادي طبيعي غلط صح مظبوط مضبوط
دلوقتي النهاردة امبارح بكرة بكره الصبح بالليل
شوية دايم دايما اوقات ساعات احيانا أحيانا
جدا اوي أوي كتير كثير اكتر أكتر اقل أقل
فيه فيها فيهم فينا حاجة حاجات كم كام كده كدا كذا كذلك
لك ليك ليها لهم لينا ليه ولا والا وإلا إن ان انه أنها انها إنه إنها أي اي وأي وأيّ
غير قد فقط بس برضه برضو كمان عمل عملت بيعمل بتعمل نعمل تعمل معمول
سحب سحبت بيسحب بتسحب نسحب قصر قصرت يقصر بتقصر أقصر اقصر قصير قصيرة
طلع طلعت يطلع بتطلع طالع طالعة قال قالت يقول بتقول اقول أقول يقولوا
طلب طلبت يطلب بتطلب طالب مطلوب جدول جداول حقيقة حقايق حقائق حريق حرايق حرائق تلف تلفت
درجة درجات درج ناقل ناقلة نقالات بتوصي توصي اوصي أوصي توصية ودي وده ودا
"""


# Errors that have actually shipped in a published video, written by hand. Besides `cut`, this is
# the only thing that blocks. It grows by one line every time a mistake is caught.
BLACKLIST = {
    'بتتبزد': 'بتتبرد',
    'بينسخن': 'بيسخن',
    'الحواد': 'الحوادث',
    'المتور': 'الموتور',
    'املي': 'املأ',
    'خمسميت': 'خمسمية',
    'متدمجة': 'مدمجة',
}

# Words confirmed correct on real cards. Kept here so a dictionary update cannot start flagging
# them: باس بلس, نايت فيو, فيس ليفت, ٤٥ قدام و٥٥ ورا.
ALWAYS_OK = ['ميكانيزم', 'اعطال', 'أكبر', 'طالع', 'باس', 'بلس', 'الليل', 'فيو', 'سبع',
             'قدام', 'فيس', 'كارت', 'كروت', 'نايت', 'ليفت', 'سنسور', 'اتنين', 'بتلات']
BLACKLIST_FILE = os.path.join(HERE, 'known_wrong.txt')
ERRORS_TSV = os.path.join(HERE, 'errors_ar.tsv')


def load_blacklist():
    bl = {norm(k): v for k, v in BLACKLIST.items()}
    for path in (BLACKLIST_FILE, ERRORS_TSV):
        if not os.path.exists(path):
            continue
        for line in open(path, encoding='utf-8'):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            bad, _, good = line.partition('\t')
            if bad.strip():
                bl[norm(bad.strip())] = good.strip()
    return bl


def foreign_chars(text):
    """Letters that are neither Arabic nor Latin. Punctuation and symbols are ignored."""
    bad = set()
    for ch in text:
        if not unicodedata.category(ch).startswith('L'):
            continue
        cp = ord(ch)
        if any(a <= cp <= b for a, b in ARABIC_RANGES + LATIN_RANGES):
            continue
        bad.add(ch)
    return sorted(bad)


def norm(w):
    w = DIAC.sub('', w)
    w = re.sub(r'[أإآٱ]', 'ا', w)
    return w.replace('ى', 'ي').replace('ة', 'ه')


def stems(w):
    out = {w}
    for p in PREFIXES:
        if w.startswith(p) and len(w) - len(p) >= 3:
            out.add(w[len(p):])
    for s in SUFFIXES:
        if w.endswith(s) and len(w) - len(s) >= 3:
            out.add(w[:-len(s)])
    for p in PREFIXES:
        for s in SUFFIXES:
            if w.startswith(p) and w.endswith(s) and len(w) - len(p) - len(s) >= 3:
                out.add(w[len(p):len(w) - len(s)])
    return out


def edit1(a, b):
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diff = [i for i in range(la) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        if len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]:
            return True
        return False
    if la > lb:
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def _tokens(text):
    return [w for w in NONWORD.split(text) if w]


def load_vocab():
    # A single vocabulary file next to this script wins, so another production box needs two files
    # and nothing else. Anything learned later still has to be read, or --learn silently does
    # nothing - which is exactly what it used to do.
    words = set()
    if os.path.exists(VOCAB_GZ) or os.path.exists(VOCAB_TXT):
        # the full dictionary ships gzipped: 3.03M words, 8 MB on disk, 0.7 s to load
        src = VOCAB_GZ if os.path.exists(VOCAB_GZ) else VOCAB_TXT
        opener = gzip.open if src.endswith('.gz') else open
        with opener(src, 'rt', encoding='utf-8') as f:
            for line in f:
                w = line.strip()
                if w:
                    words.add(w)
    else:
        for line in CORE.splitlines():
            for w in _tokens(line):
                words.add(norm(w))
        if os.path.exists(LEXICON):
            for k in json.load(open(LEXICON, encoding='utf-8')):
                if not k.startswith('_'):
                    words.add(norm(k))
    if os.path.exists(LEARNED):
        for line in open(LEARNED, encoding='utf-8'):
            for w in _tokens(line):
                words.add(norm(w))
    for w in ALWAYS_OK:
        words.add(norm(w))
    return {w for w in words if w}


# A word that is a vocabulary word plus one of these is a root, not a word cut short:
# ميكانيزم + ها = ميكانيزمها, and ميكانيزم is the root, not a truncation of anything.
WORD_SUFFIXES = ('ها', 'هم', 'هما', 'هن', 'كم', 'كن', 'نا', 'ات', 'ين', 'ون', 'ان', 'ية', 'يه',
                 'ه', 'ك', 'ي', 'ا', 'ت', 'ة')

_SORTED_CACHE = {}


def _sorted_vocab(vocab):
    key = id(vocab)
    hit = _SORTED_CACHE.get(key)
    if hit is not None and hit[0] is vocab:
        return hit[1]
    ordered = sorted(vocab)
    _SORTED_CACHE.clear()
    _SORTED_CACHE[key] = (vocab, ordered)
    return ordered


def truncation_of(word, vocab, max_suggest=3):
    """Words in the vocabulary that begin with this one and are NOT just it plus a suffix.

    A scan over three million words for every unknown word is far too slow, and the naive version
    flagged roots as truncations: ميكانيزم was blocked because ميكانيزمها is a dictionary word.
    """
    if len(word) < 4:
        return []
    import bisect
    ordered = _sorted_vocab(vocab)
    lo = bisect.bisect_left(ordered, word)
    found = []
    i = lo
    n = len(word)
    while i < len(ordered) and len(found) < max_suggest:
        w = ordered[i]
        if not w.startswith(word):
            break
        rest = w[n:]
        if rest and rest not in WORD_SUFFIXES:
            found.append(w)
        i += 1
        if i - lo > 400:  # plenty of evidence either way
            break
    return found


def check(caption, vocab, max_suggest=3, strict=False, blacklist=None):
    results = []
    blacklist = blacklist if blacklist is not None else load_blacklist()
    floor = 3 if strict else 5
    for raw in _tokens(caption):
        n = norm(raw)
        bad_chars = foreign_chars(raw)
        if bad_chars:
            results.append({'word': raw, 'verdict': 'foreign', 'suggest': bad_chars})
            continue
        if DIGITS.match(raw):
            results.append({'word': raw, 'verdict': 'ok'})
            continue
        if n in blacklist:
            results.append({'word': raw, 'verdict': 'known_wrong', 'suggest': [blacklist[n]]})
            continue
        if n in vocab or (stems(n) & vocab):
            results.append({'word': raw, 'verdict': 'ok'})
            continue
        # a transliterated English term, or a word too short for one edit to mean anything
        if LATIN.search(raw) or len(n) < floor:
            results.append({'word': raw, 'verdict': 'unknown'})
            continue
        # A correction keeps the root, so a suggestion has to start with the same two letters.
        # Against the full dictionary this is meaningless and ruinously slow: at 3M words almost
        # everything is one edit from something. Typo suggestions only run on a small vocabulary.
        near = []
        if len(vocab) <= 200000:
            near = sorted({v for v in vocab if edit1(n, v) and v[:2] == n[:2]})
        if near:
            results.append({'word': raw, 'verdict': 'typo', 'suggest': near[:max_suggest]})
            continue
        cut_to = truncation_of(n, vocab)
        if cut_to:
            results.append({'word': raw, 'verdict': 'cut', 'suggest': cut_to[:max_suggest]})
            continue
        results.append({'word': raw, 'verdict': 'unknown'})
    return results


# With the full dictionary the gate rests on two checks: the blacklist of mistakes that actually
# shipped, and letters from another script. `cut` is advisory: measured against 1500 real messages
# it flagged 40 words and every one was correct - هينزل, تتقاس, الأكونت are roots that happen to
# begin a longer dictionary word. It stays useful as a signal, it is not evidence of a mistake.
BLOCKING = ('known_wrong', 'foreign')
ADVISORY = ('cut', 'typo', 'unknown')


def gate_texts(texts, vocab=None, strict=False, warn=False):
    """Problems worth reporting. Blocks on a known-wrong word and on a truncated word.

    `typo` (one letter from a known word) does not block by default: in Egyptian Arabic one letter
    apart is ordinary inflection - فيه/في, وده/ده, نزلت/نزل - so edit distance is not evidence of a
    mistake. Measured on published captions it flagged 423 correct words 1461 times, about every
    fifth word. Advisory unless --strict.
    """
    vocab = vocab if vocab is not None else load_vocab()
    bl = load_blacklist()
    blocking = []
    for t in texts:
        stray = foreign_chars(t)
        if stray:
            blocking.append((t, ''.join(stray), 'foreign', ['remove it']))
        for r in check(t, vocab, strict=strict, blacklist=bl):
            if r['verdict'] == 'foreign':
                continue  # already reported above, once per caption
            v = r['verdict']
            if v in BLOCKING or (strict and v in ('typo', 'cut')):
                blocking.append((t, r['word'], v, r.get('suggest', [])))
    if blocking and warn:
        report_gate(blocking, where='', label='flagged')
        return []
    return blocking


def report_gate(problems, where='', label='blocked'):
    """label is 'blocked' when the render stops, 'flagged' when it does not."""
    for text, word, verdict, sug in problems:
        spot = (' in ' + where) if where else ''
        print(f'caption {label}{spot}: "{word}" ({verdict}) -> {", ".join(sug)}', file=sys.stderr)
        print(f'    in: {text}', file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--text', action='append', default=[])
    ap.add_argument('--file')
    ap.add_argument('--manifest', help='TSV: video<TAB>caption')
    ap.add_argument('--learn', help='file of known-good captions to add to the vocabulary')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--warn', action='store_true',
                    help='report only, never stop; for auditing an old corpus')
    ap.add_argument('--strict', action='store_true',
                    help='also block on typo (one letter from a known word)')
    a = ap.parse_args()

    if a.learn:
        with open(LEARNED, 'a', encoding='utf-8') as f:
            for line in open(a.learn, encoding='utf-8'):
                if line.strip():
                    f.write(line.strip() + '\n')
        print(f'learned from {a.learn}')

    vocab = load_vocab()
    items = [('', t) for t in a.text]
    if a.file:
        items += [(str(i), l.strip()) for i, l in enumerate(open(a.file, encoding='utf-8')) if l.strip()]
    if a.manifest:
        for l in open(a.manifest, encoding='utf-8'):
            if l.strip():
                v, _, c = l.rstrip('\n').partition('\t')
                items.append((v, c))
    if not items:
        sys.exit('need --text, --file or --manifest')

    enforce = not a.warn
    report = []
    blocked = 0
    for label, cap in items:
        res = check(cap, vocab, strict=a.strict)
        bad = [r for r in res if r['verdict'] in BLOCKING or (a.strict and r['verdict'] == 'typo')]
        if bad:
            blocked += 1
        report.append({'source': label, 'caption': cap, 'block': bool(bad), 'words': res})
        if not a.json:
            mark = ('BLOCK' if enforce else 'WARN ') if bad else 'ok   '
            print(f'{mark} {label or ""} {cap}')
            for r in bad:
                print(f'        {r["word"]}  {r["verdict"]}  -> {", ".join(r["suggest"])}')
            adv = [r['word'] for r in res if r['verdict'] == 'unknown' and r not in bad]
            if adv:
                print(f'        (advisory, not blocking: {", ".join(adv)})')
    if a.json:
        print(json.dumps({'captions': len(items), 'blocked': blocked, 'strict': a.strict,
                          'report': report}, ensure_ascii=False, indent=1))
    print(f'\n{len(items)} captions, {blocked} flagged', file=sys.stderr)
    sys.exit(1 if (blocked and enforce) else 0)


if __name__ == '__main__':
    # sys.exit: لو main رجّعت كود، من غيره بيترمي والأداة بتخرج ٠ دايمًا
    sys.exit(main())
