#!/usr/bin/env python3
"""Post-correct Arabic ASR output for Egyptian car-part names.

ASR writes what it hears (TTS says Egyptian: قربة -> "إربة", طرمبة -> "ترومبة"),
we want the channel's written spelling. Normalises alef/ta-marbuta, then maps
word stems both with and without the definite article.
"""
import json, re

DIAC = re.compile(r'[\u064B-\u0652\u0670\u0640]')

def norm(w):
    w = DIAC.sub('', w)
    w = w.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ة', 'ه').replace('ى', 'ي')
    return w

def load(path):
    raw = json.load(open(path, encoding='utf-8'))
    return {norm(k): v for k, v in raw.items() if not k.startswith('_')}

def fix_word(word, lex):
    w = word.strip()
    n = norm(w)
    if n in lex:
        return lex[n], True
    if n.startswith('ال') and n[2:] in lex:
        return 'ال' + lex[n[2:]], True
    if n.startswith('و') and n[1:] in lex:
        return 'و' + lex[n[1:]], True
    if n.startswith('وال') and n[3:] in lex:
        return 'وال' + lex[n[3:]], True
    return w, False

def fix_segments(segs, lex):
    hits = []
    for seg in segs:
        for w in seg.get('words', []):
            new, changed = fix_word(w['w'], lex)
            if changed:
                hits.append((w['w'], new))
            w['w'] = new
    return segs, hits

if __name__ == '__main__':
    import sys
    lex = load('/workspace/pipeline/lexicon_ar.json')
    for t in sys.argv[1:]:
        print(t, '->', fix_word(t, lex))
