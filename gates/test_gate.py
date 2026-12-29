#!/usr/bin/env python3
"""Regression test for the caption spell gate.

Every case here is one that actually happened. Run it before shipping any change:

    python3 test_gate.py

Exit 0 means the gate is safe to use. Anything else means do not ship it.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import caption_spellcheck as cs  # noqa: E402

FAILS = []


def expect_pass(label, text, vocab):
    probs = cs.gate_texts([text], vocab=vocab, strict=False, warn=False)
    if probs:
        FAILS.append(f'{label}: should pass but blocked {probs}')


def expect_block(label, text, vocab, want=None):
    probs = cs.gate_texts([text], vocab=vocab, strict=False, warn=False)
    if not probs:
        FAILS.append(f'{label}: should block but passed ({text})')
        return
    if want and not any(want == p[1] for p in probs):
        FAILS.append(f'{label}: blocked {[p[1] for p in probs]}, wanted {want}')


def main():
    vocab = cs.load_vocab()

    # 1. Arabic punctuation used to be glued onto the word in front of it, turning "word," into
    #    a typo. A word before a comma and the same word alone must both pass.
    expect_pass('comma', 'حصان، قوي', vocab)
    expect_pass('no comma', 'حصان قوي', vocab)
    expect_pass('question mark', 'إيه ده؟', vocab)
    expect_pass('semicolon', 'الطلمبة؛ بتتبرد', vocab)

    # 2. Digits are not words.
    expect_pass('digits', '١٢ بار', vocab)
    expect_pass('single digit', '٨', vocab)
    expect_pass('mixed digits', 'كاوتش ٢٠٥/٥٥', vocab)

    # 3. The core Egyptian words that were blocked most often in production.
    for w in ['فيه', 'كم', 'لك', 'ولا', 'ده', 'ودي', 'أي', 'غير', 'قد', 'فقط', 'عمل', 'سحب',
              'ناقل', 'درجة', 'حقيقة', 'جدول', 'يطلع', 'يقصر', 'أقصر', 'بتقول', 'بيطلب',
              'بتوصي', 'حريق', 'تلف', 'إتش', 'جارد', 'تايم', 'زد', 'إف', 'إن', 'بي']:
        expect_pass(f'common word {w}', f'كلام {w} كلام', vocab)

    # 4. Transliterated English terms are not misspellings.
    expect_pass('latin', 'اتنين sensor', vocab)
    expect_pass('latin word', 'TAIM', vocab)

    # 5. A word learned with --learn has to count, or --learn silently does nothing.
    learned = os.path.join(HERE, 'vocab_learned.txt')
    backup = None
    if os.path.exists(learned):
        backup = open(learned, encoding='utf-8').read()
    try:
        with open(learned, 'a', encoding='utf-8') as f:
            f.write('قرطاسية\n')
        v2 = cs.load_vocab()
        if cs.norm('قرطاسية') not in v2:
            FAILS.append('learn: word written by --learn is not in the loaded vocabulary')
        expect_pass('learned word in a caption', 'القرطاسية هنا', v2)
    finally:
        if backup is None:
            if os.path.exists(learned):
                os.remove(learned)
        else:
            open(learned, 'w', encoding='utf-8').write(backup)

    # 6. The mistakes that actually shipped must block, from the blacklist.
    #    بتلات is NOT one of them: بتلات شهور is correct Egyptian, and it used to be blocked here.
    for bad, want in [('الطلمبة بتتبزّد بالبنزين', 'بتتبزّد'),
                      ('الطنبور الرقيق بينسخن ويلوى', 'بينسخن'),
                      ('وبيتغيّر مع الحواد', 'الحواد'),
                      ('المتور بيسخن', 'المتور'),
                      ('املى الزيت', 'املى'),
                      ('خمسميت جنيه', 'خمسميت'),
                      ('القطع متدمجة', 'متدمجة')]:
        expect_block(f'known wrong {bad}', bad, vocab, want=want)

    # 7. `cut` is advisory, not blocking. Measured on 1500 real messages it flagged 40 words and
    #    every one was correct: هينزل, تتقاس, الأكونت are roots that begin a longer dictionary word.
    expect_pass('cut is advisory', 'ميكانيزم جديد', vocab)
    for w in ['ميكانيزم', 'اعطال', 'الأكونت', 'هينزل', 'تتقاس', 'هيخلي', 'ريكاب', 'تايتل']:
        expect_pass(f'root not cut {w}', f'كارت {w} جديد', vocab)

    # 7b. The words confirmed on real cards must pass even under --strict.
    #     Check the word itself: the sentence around it is only scaffolding.
    for w in ['أكبر', 'طالع', 'باس', 'بلس', 'الليل', 'فيو', 'سبع', 'قدام', 'فيس', 'ميكانيزم', 'اعطال']:
        probs = cs.gate_texts([f'كارت {w} جديد'], vocab=vocab, strict=True, warn=False)
        hit = [p for p in probs if p[1] == w]
        if hit:
            FAILS.append(f'strict must not flag {w}: {hit}')

    # 8. A foreign glyph must block, and be reported once - not once per check.
    expect_block('foreign glyph', 'البيتل ' + chr(0xD2C0), vocab, want=chr(0xD2C0))
    probs = cs.gate_texts(['البيتل ' + chr(0xD2C0)], vocab=vocab, strict=False, warn=False)
    if sum(1 for p in probs if p[1] == chr(0xD2C0)) != 1:
        FAILS.append(f'foreign glyph reported {len(probs)} times, should be once')

    # 9. The whole verified corpus passes with zero blocks.
    corpus = os.path.join(HERE, 'captions_verified.txt')
    if os.path.exists(corpus):
        lines = [l.strip() for l in open(corpus, encoding='utf-8') if l.strip()]
        probs = cs.gate_texts(lines, vocab=vocab, strict=False, warn=False)
        if probs:
            FAILS.append(f'corpus: {len(probs)} blocks on {len(lines)} verified captions: {probs[:3]}')

    # 10. --strict still blocks typos, which is what it is for.
    if not cs.gate_texts(['الطلمبة بتتبزّد بالبنزين'], vocab=vocab, strict=True, warn=False):
        FAILS.append('strict: a typo should block under --strict')

    # 11. The CLI blocks by default on the three precise checks; --warn never stops.
    exe = os.path.join(HERE, 'caption_spellcheck.py')
    r = subprocess.run([sys.executable, exe, '--text', 'المتور بيسخن'], capture_output=True, text=True)
    if r.returncode == 0:
        FAILS.append('cli default exited 0 on a blacklisted word')
    r = subprocess.run([sys.executable, exe, '--text', 'المتور بيسخن', '--warn'],
                       capture_output=True, text=True)
    if r.returncode != 0:
        FAILS.append(f'cli --warn exited {r.returncode}, should be 0')
    r = subprocess.run([sys.executable, exe, '--text', 'الطلمبة بتتبرد بالبنزين'],
                       capture_output=True, text=True)
    if r.returncode != 0:
        FAILS.append(f'cli default exited {r.returncode} on a clean caption')

    # 12. A correction keeps the root: a suggestion must share the first two letters.
    res = cs.check('الطلمبة بتتبزّد', vocab, strict=False)
    sug = [w for w in res if w['word'] == 'بتتبزّد']
    if sug and sug[0].get('suggest') and not all(s[:2] == 'بت' for s in sug[0]['suggest']):
        FAILS.append(f'prefix rule: suggestions {sug[0]["suggest"]} do not share the first two letters')

    # 13. A blacklist entry must not be a word the user actually uses.
    #     بتلات شهور is correct Egyptian; it sat on the blacklist and blocked a real caption.
    #     Any entry found in the corpus has to be explained in known_wrong.exceptions.
    corpus = os.path.join(HERE, 'corpus_words.txt')
    if os.path.exists(corpus):
        used = {w.strip() for w in open(corpus, encoding='utf-8') if w.strip()}
        exc_path = os.path.join(HERE, 'known_wrong.exceptions')
        explained = set()
        if os.path.exists(exc_path):
            for line in open(exc_path, encoding='utf-8'):
                if line.strip() and not line.startswith('#'):
                    explained.add(cs.norm(line.split('\t')[0].strip()))
        for bad in cs.load_blacklist():
            if bad in used and bad not in explained:
                FAILS.append(f'blacklist: "{bad}" is a word the user really uses, and it is not '
                             f'explained in known_wrong.exceptions')

    if FAILS:
        print(f'FAIL ({len(FAILS)})')
        for f in FAILS:
            print('  -', f)
        sys.exit(1)
    print('PASS: every case behaved')


if __name__ == '__main__':
    # sys.exit: لو main رجّعت كود، من غيره بيترمي والأداة بتخرج ٠ دايمًا
    sys.exit(main())