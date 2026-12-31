# دين مفتوح — حاجات معروفة ومش متصلحة

كل بند هنا: **إيه** · **ليه خطر** · **اللي بيقفله**. البند اللي بيتقفل بيتشال،
ومابيفضلش هنا للذكرى.

**اتقفل (٣١ ديسمبر):** القاموس ومصدره ومولّده بقوا في الريبو ومتطابقين —
`tools/lexicon_build.py` بيبني `lexicon_ar.json` من `lexicon/terms_master.csv` +
`lexicon/wrong_forms.csv`، و`tools/lexicon_consistency.py` بيقارن. `blocking`
بقى عمود في الـCSV، والقايمة الثابتة اللي كانت في الكود اتشالت.

---

## ١) بوابات على خط الإنتاج لسه مش في الريبو

**إيه:** ٢٧ بوابة من ٤٣ (جرد `gates/INVENTORY_BOX.csv` مقابل `gates/`).

**ليه خطر:** البوابة اللي على بوكس واحد ومش في الريبو بتختفي مع البوكس.

**اللي بيقفله:** نقل كل اسم في `gates/INVENTORY_DEBT.txt` لـ`gates/` باختباره
السلبي. الرقم بيتقاس بـ`tools/gates_inventory.py` ومابيطولش.

---

## ٢) `check_numbers_csv` جاهزة ومش شغالة — البارسر مش في الريبو

**إيه:** `tools/check_numbers_csv.py` بتقارن الرقم المسجّل في `numbers.csv` بالرقم
المكتوب بالحروف في نص الادعاء اللي جنبه. **بتستورد `gates/check_numbers_source.py`**
اللي فيه `numbers_in_line` · `strip_idioms` · `unit_variants` — **والملف ده مش في
الريبو** (في `gates/INVENTORY_DEBT.txt`).

**ليه خطر:** من غير البارسر مفيش مقارنة. البوابة بترجع **٢ «مش قادر»** بسبب مسمّى،
ومش في `SUITE_RENDER` — يعني الحماية اللي المفروض تمسك ٣ تعارضات (`ep99` سطر ١٨
و٢٠ · `ep97` سطر ٢٩) لسه مش شغالة.

**وتعارض شكل محتاج عيّنة:** البوابة بتفترض `value` · `claim` · `line`،
و`gates/check_card_line.py` بيقرا `numbers.csv` بـ`card` · `number` · `text` · `unit`.
واحد منهم غلط.

**اللي بيقفله:** `check_numbers_source.py` + عيّنة `numbers.csv` حقيقية. بعدها:
ينقل لـ`gates/`، يدخل `SUITE_RENDER`، وياخد اختباره السلبي.
