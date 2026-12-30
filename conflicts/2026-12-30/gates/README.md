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

## حالات اتصلحت (بوابات بتعدّي وهي مش بتقيس)

كل حالة هنا ليها اختبار بيثبت إنها اتصلحت، ومكتوب معاها الاختبار نفسه.

### ١) `audit_sources` — «سبعين وتمانين» كانت بتتحسب ١٥٠
`words_to_numbers` كان بيجمع أي كلمات عدد متتالية، فـ«سبعين وتمانين مللي» طلعت ١٥٠، والأداة تدوّر على ١٥٠ في المصدر (اللي بيقول «70 and 80 mm») وتفشل ادعاء مسنود.
**الإصلاح:** كلمتين عشرات ورا بعض = قايمة مش جمع.
**الاختبار:** `words_to_numbers('سبعين وتمانين')` → `[70, 80]` · `words_to_numbers('مية وخمسين')` → `[150]` · `words_to_numbers('ميتين وعشرين')` → `[220]`.

### ٢) `check_numbers_source` — ملف كله تعليقات كان بيعدّي
كان بيقرا `sources.txt` كنص كامل، فلو الرقم مكتوب جوّه تعليق (`# 220`) بيقول PASS على ملف مفيهوش سطر مصدر واحد.
**الإصلاح:** `gates/srclines.py` بيتخطى التعليقات، وصفر سطر مصدر = FAIL.
**الاختبار:** `sources.txt` فيه `# 220` بس و`numbers.csv` فيه ٢٢٠ → `-- FAIL: كله تعليقات — صفر سطر مصدر`.

### ٣) `check_photos` — مسار ثابت بدل المخرج المسلَّم
كانت بتفتح مسار الصورة من `beats.csv`؛ لما المسار بقى `.mp4` قالت `0/5` على رسومات سليمة.
**الإصلاح:** بتاخد ٣ فريمات من الفيديو المسلَّم (١٠٪ · ٥٠٪ · ٩٠٪) وتشغّل نفس الفحوصات، والتلاتة لازم يعدّوا.
**الاختبار:** على ماستر s107 → `5/5 نضيفة`، وعلى نفس الملف قبل الإصلاح → `0/5`.

### ٤) `check_sources` — مسار غلط في `gate_all`
البوابة بتاخد مجلد السكربت (`fline/<الحلقة>`)، و`gate_all` كان بيمررلها مجلد المخرج (`queue_v6/<الحلقة>`) → `FileNotFoundError` → FAIL على حلقة سليمة.
**الإصلاح:** `gate_all` بيمرر `os.path.dirname(script)`.
**الاختبار:** `check_sources queue_v6/s107` → خطأ · `check_sources fline/s107` → PASS · `gate_all s107` → ٢١/٢١.

### ٥) `check_names` — ملف الأسماء النصي كان بيتقرا JSON
`terms.txt` النصي كان بيوقع `JSONDecodeError` بدل ما يتقرا سطر سطر.
**الإصلاح:** لو الملف مش JSON، يتقرا سطر لكل اسم.
**الاختبار:** `check_names queue_v6/ep40` (terms.txt نصي) → بيفحص عادي، مش بيقع.
