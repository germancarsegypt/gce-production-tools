# caption gate — production

**This is the version that goes on every production box.** Five small files, no big dictionary.

```
caption_spellcheck.py       the gate
vocab_ar.txt                528 words, 5 KB
known_wrong.txt             the blacklist, grows by one line per caught mistake
known_wrong.exceptions      blacklist entries that do appear in real speech, with the reason
corpus_words.txt            14,415 words the user really uses - the guard against a bad blacklist
test_gate.py                run this before shipping any change
captions_verified.txt       the seed captions
```

## Why no big dictionary here

A three-million-word dictionary only feeds `typo` suggestions, and `typo` does not block. Measured
on 1500 real messages the small and the big dictionary block **exactly the same two lines**. The big
one costs 300 MB of RAM per box and buys zero extra blocking. Six production boxes is 1.8 GB for
nothing. It lives in `../dev/` for development only.

## What blocks

| check | what it means |
|---|---|
| `foreign` | a **letter** from another script. A Korean glyph shipped inside a published caption and nothing noticed. |
| `known_wrong` | the word is on the blacklist of mistakes that have actually shipped. |

Everything else — `typo`, `cut`, `unknown` — is advisory and never stops a render.

## Install in three lines

```python
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'gates/production'))
from caption_spellcheck import gate_texts, report_gate
if gate_texts(lines): report_gate(gate_texts(lines)); sys.exit(3)
```

Or from a shell before the render step:

```sh
python3 gates/production/caption_spellcheck.py --manifest captions.tsv || exit 3
```

Exit 3 means a caption was blocked and nothing was rendered:

```
caption blocked in card headline: "المتور" (known_wrong) -> الموتور
    in: المتور بيسخن
```

## The blacklist is the strength

Add a line to `known_wrong.txt` every time a mistake is caught, from any line:

```
wrong<TAB>correct
بتتبزّد	بتتبرد
```

Current seed (in `BLACKLIST`, so it survives a lost file): بتتبزّد، بينسخن، الحواد، المتور، املى،
خمسميت، متدمجة.

**A blacklist entry must not be a word the user actually uses.** بتلات was on the list and blocked
«بتلات شهور», which is correct Egyptian. It is off the list now, and `test_gate.py` refuses any
entry found in `corpus_words.txt` unless `known_wrong.exceptions` explains it.

## Test before shipping

```sh
python3 test_gate.py
```

Exit 0 means every case behaved. Every case in it happened for real.

## Measured
1500 real Egyptian messages: **1 blocked (0.07%)** — الحواد, and its only appearance in that
corpus is a message quoting the defective caption itself. No false positives. Gate cost: ~2 ms per
caption.
