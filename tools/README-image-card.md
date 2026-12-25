# image_card.py — still image to an animated Arabic card (the rebuild path for dead shots)

A dead shot is rebuilt, not decorated. This turns a still into a real 30 fps shot with camera motion
and burned-in Arabic text.

## Run
    python3 /workspace/tools/image_card.py --image shot.png --out card.mp4 \
        --line "البوجيه الأصلي" --line "نسبة الانضغاط 10.5:1" \
        --duration 4 --motion in --prescale 0.88 --bg '#F5F1E8'

Options: `--size 1080x1920`, `--fps 30`, `--zoom 1.10` (plain zoom only), `--prescale 0.88` (default),
`--bg` background colour, `--font-size 84` (default since 25 Dec), `--crf 20`, `--text-file lines.txt`
(one line per row), `--crop-wide 0.8` (manual 4:5 crop for one wide single-object photo).

## Pre-scale, and why it is the default
With `--prescale 0.88` the image starts at 88 % of the frame on a solid background and grows to 100 % over
the clip. The frame ends on the **full image with zero crop**, while the motion is a real camera move.
`--prescale 0` falls back to a plain zoom, which crops about 5 % per side at 1.10.

### الصورة من فوق، والكابشن تحتها على طول (٢٥ ديسمبر)

قبل: الصورة في **نص الكادر**، فبيطلع فراغ فوق زي اللي تحت بالظبط. الفراغ اللي تحت مقصود
(كابشن وزراير تيك توك)، واللي فوق بيخلي الفيديو يبان مقطوع من أوله.

بعد:
- الصورة بتبدأ من فوق بعد هامش أمان **٥.٥٪** من الطول.
- الكابشن بيقعد تحت آخر بكسل من الصورة بفاصل ٤٠px + ارتفاع سطر (النص متثبّت بـ`\an2`،
  فمكانه لازم يشيل ارتفاع السطر وإلا بيركب على الصورة).
- الصورة + الكابشن ما بينزلوش تحت **٧٨٪** من الطول — دي منطقة واجهة المنصة.
- الـ`key-bg` بيقصّ على **حدود القطعة** قبل حساب التكبير. من غير كده الصورة بتتكبر على
  مقاس الورقة الفاضية حوالين القطعة، والقطعة تفضل صغيرة.

| الحالة | الفراغ فوق | آخر المحتوى |
|---|---|---|
| قبل (نص الكادر) | ٢١.٤٪ | ٦٣٪ |
| بعد — صورة عريضة (فلتر بوش) | **٦.٩٪** | ٤٩.٨٪ |
| بعد — صورة طويلة (فلتر MANN) | **٦.٧٪** | ٧٧.٦٪ |

الصورة العريضة بتسيب فراغ أكبر تحت، وده مش عيب في التخطيط: التكوين عريض أصلًا. حل القص
الأفقي موجود كخيار يدوي `--crop-wide 0.8`، بس **اتجرب على صورة «علبة + قطعة» فقصّ
العلبة والقطعة** — فمش افتراضي.

**خط افتراضي ٨٤ مش ٦٤:** اتقاس على نفس الصورة، النص بقى مقروء على الموبايل من غير ما
يزحم الصورة.

## Text
Every line is wrapped in U+202B … U+202C before it goes into the ASS file, so mixed Arabic/Latin lines keep
the right word order (a bare canvas/libass line defaults to LTR paragraph order). Lines are centred, bottom
aligned, stacked at 74 % of the frame height, and pushed down by 1.35 x the font size per line.

## Measured 2026-12-23 (thumb_ep45_bal.png, 1080x1920, 4 s)
| build | wall | size | gate |
|---|---|---|---|
| plain zoom 1.10 | 7.6 s | 436 KB | PASS, 0 frozen segments |
| prescale 0.88 | 8.1 s | 418 KB | PASS, 0 frozen segments |

Output is verified by `gate_freeze.py` (the publish gate's own `freezedetect` command) before the tool
reports success, and the resolution/fps/frame count are read back from the file.

## الخلفية: الصورة كانت بتطلع مستطيل جوه كارت كريمي

اتقاس على ٦٢ صورة حقيقية من الأرشيف: **٥٤ منهم (٨٧٪) خلفيتهم أبيض ناصع `#FFFFFF`**.
مع `--prescale` الصورة بتتحط على خلفية الكارت الكريمي، فبتطلع مستطيل أبيض واضح حوالين
المنتج — الكارت بيبان ملزوق مش متصمّم.

### `--key-bg` — للأبيض (٥٤ من ٦٢)

بيقص الأبيض ويحوّله شفاف، والصورة بتتحط على لون الكارت مباشرة:

```
python3 tools/image_card.py --image a167_1_x2.jpg --out card.mp4 \
    --line "فلتر الزيت المسدود" --line "بيخنق الموتور" --key-bg
```

فيه حماية: لو المنتج نفسه فاتح، القص هيأكله — فبيتحسب نص الصورة بعد القص، ولو أكتر من
٧٥٪ منها اتشال، القص بيترفض والكارت بيرجع للطريقة العادية (اتأكد على صورة كلها أبيض:
القص اترفض).

### `--bg auto` — للملوّن (٨ من ٦٢)

الصور اللي خلفيتها أصفر/أحمر/رمادي مش بتتصلح بالقص (هتفضل مستطيل ملوّن). بدل كده لون
الكارت بياخد لون خلفية الصورة نفسه، فبتدوب فيه:

```
python3 tools/image_card.py --image p190_x2.jpg --out card.mp4 --line "..." --bg auto
```

`auto` بيقرا لون الأركان الأربعة: `a167_1` → `#FFFFFF` · `p190_x2` → `#FFEF03` ·
`p167_x2` → `#FBCFCF` · `a182_2_x2` → `#E1E0E1`.

### القياس

| | قبل | بعد |
|---|---|---|
| كارت واحد ٤ ثواني 1080x1920 (بـ`--key-bg`) | ١٠.١ ثانية | **٧.٦ ثانية** |
| دفعة ١٠ كروت من صور حقيقية (`--key-bg`) | — | **٦٤.٣ ثانية** (٦.٤/كارت، ١٠/١٠ نجحوا) |
| مستطيل أبيض حوالين المنتج | ٥٤ من ٦٢ صورة | **صفر** |

`batch_cards.py` بقى بياخد `--key-bg` كمان، فالدفعة كلها بتتظبط بفلاج واحد.

### القاعدة النهائية (قرار محمد ٢٤ ديسمبر)

**خلفية الكارت كريمي دايمًا.** الصورة اللي خلفيتها ملوّنة مش بتدوب في الكريمي، فبتطلع
مستطيل ملوّن بيكسر هوية القناة. القرار: **القص افتراضي، واللي القص بيرفضه بيتستبعد**.

القرار مش من لون الأركان — من **نتيجة القص نفسها**:

| القياس | القرار |
|---|---|
| ما تبقّى من نص الصورة بعد القص < ٢٥٪ | استبعاد `product_too_light` (المنتج نفسه فاتح، القص بيأكله) |
| الحدود اللي فضلت معتمة > ٢٥٪ | استبعاد `colored_border` (خلفية ملوّنة هتفضل مستطيل) |
| غير كده | قص ورندر عادي |

على ٦٢ صورة حقيقية من الأرشيف: **٤٦ بتتقص وتترسم (٧٤٪)** · ١٢ `colored_border` ·
٤ `product_too_light`.

`image_card.py` بيخرج بـ**exit 4** لما يستبعد صورة، و`batch_cards.py` بيحسبها `skip`
مش `fail` — الدفعة بتكمل والملخص بيقول كام اتستبعد.

`--bg auto` (لون الكارت = لون الصورة) فضل موجود **كخيار يدوي بس**، ومش بيتفعّل تلقائي
ولا في `batch_cards.py`. الكارت الأصفر وسط حلقات كريمي بيكسر الهوية، والكابشن الأبيض
على أصفر قراءته تعبانة.

**قاعدة محتوى تانية:** متبنيش كارت على صورة الماركة هي كل محتواها (لوجو كبير زي
`MANN FILTER`). الماركة على القطعة نفسها مسموحة، لكن كارت كله لوجو بيبان إعلان لماركة
مش محتوى — استخدم صورة لنفس القطعة من غير اللوجو الكبير.

## `--text-gap` — المسافة بين النص والقطعة

لما الصورة كبيرة، النص بيلزق في القطعة. `--text-gap 20` بينزّل النص ٢٠ بكسل لتحت:

```
python3 tools/image_card.py --image a174_1_x2.jpg --out card.mp4 \
    --line "..." --line "..." --text-gap 20
```

اتأكد بالقياس: موضع أعلى النص اتحرك من y=1370 لـ1390 بالظبط لما `--text-gap 20`.

**ملاحظة على الكونفرتر:** `p182_x2` فيه سدادة شحن وردية فوق. مش بتتشال بالقص — لو
اتشالت بلون هيبان مكانها فاضي في نص القطعة. عندنا `a182_1_x2` للقطعة نفسها **من غير
السدادة**، وده اللي يتستخدم في الكارت.
