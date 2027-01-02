# البوابات — قايمة مولّدة من `gate_all.py` نفسه (مش مكتوبة بالإيد)

عدد البوابات اللي `gate_all` بيشغّلها: **53**

الكود: 0 PASS · 2 MISSING · 3 FAIL · 4 COULD-NOT-RUN · 1 محجوز لـ`gate_all`.

| # | البوابة |
|---|---|
| 1 | `check_dims.py` |
| 2 | `check_audio.py` |
| 3 | `check_audio_engine.py` |
| 4 | `check_vo_dirs.py` |
| 5 | `check_vo_dup.py` |
| 6 | `check_vo_vs_display.py` |
| 7 | `check_vo_tail.py` |
| 8 | `check_card_sources.py` |
| 9 | `check_numbers_words.py` |
| 10 | `check_av_sync.py` |
| 11 | `check_master_dur.py` |
| 12 | `check_vo_match.py` |
| 13 | `check_bitrate.py` |
| 14 | `check_column_ink.py` |
| 15 | `check_safe_margin.py` |
| 16 | `check_latin.py` |
| 17 | `check_units.py` |
| 18 | `check_numbers_source.py` |
| 19 | `check_image_status.py` |
| 20 | `check_card_zoom.py` |
| 21 | `check_text_overlap.py` |
| 22 | `check_wrap.py` |
| 23 | `check_label_bounds.py` |
| 24 | `check_card_img.py` |
| 25 | `check_removed.py` |
| 26 | `check_script_numbers.py` |
| 27 | `check_transcript_fresh.py` |
| 28 | `check_photos.py` |
| 29 | `check_names.py` |
| 30 | `check_vo_manifest.py` |
| 31 | `check_card_wording.py` |
| 32 | `check_speech_rate.py` |
| 33 | `check_hook.py` |
| 34 | `check_hook_visual.py` |
| 35 | `check_card_line.py` |
| 36 | `check_line_coverage.py` |
| 37 | `check_script_sourced.py` |
| 38 | `check_image_license.py` |
| 39 | `check_no_mixed_engine.py` |
| 40 | `check_tmp_paths.py` |
| 41 | `check_vo_count.py` |
| 42 | `check_caption_in_script.py` |
| 43 | `check_master_audio.py` |
| 44 | `check_master_newer_than_vo.py` |
| 45 | `check_text_parity.py` |
| 46 | `check_card_map.py` |
| 47 | `check_glossary.py` |
| 48 | `check_claims.py` |
| 49 | `check_refused_claims.py` |
| 50 | `check_card_frames.py` |
| 51 | `check_suitability.py` |
| 52 | `check_number_pixels.py` |
| 53 | `check_zoom.py` |

## بوابات موجودة ومش في الطقم (17)

- `check_attribution.py`
- `check_bed_credit.py`
- `check_card_bg.py`
- `check_card_sourced.py`
- `check_chain.py`
- `check_density.py`
- `check_desc_has_quotes.py`
- `check_duplicate.py`
- `check_fetch_substance.py`
- `check_lexicon_rebuild.py`
- `check_line_class.py`
- `check_line_sources.py`
- `check_motion.py`
- `check_numbers_sourced.py`
- `check_tt_bg.py`
- `check_tt_safe.py`
- `check_vo_transcript.py`

## المعروف عن الحدود

- `check_duplicate` (جديدة) بتقارن **نص** مش معنى: مطابق = FAIL، بس حلقة بموضوع واحد وعنوانين مختلفين (ep41/«الرجل على الدواسة» مقابل ep54/«الكرسي») مش هتتمسك بالعنوان لوحدها.
- `check_card_sourced` بتقرا نص الكارت من **ملف**، مش من الشاشة.
- `check_card_sources` بترجع WARN مش FAIL.

## الاستيرادات من برّه — القايمة الكاملة (مولّدة بـ`ast`، مش `grep`)

اتفحصت **٨٨ ملف** في `gates/`. **اللي بيتستورد من برّه `gates/` و`tools/` والمكتبة القياسية: ٤ بس.**

| الموديول | نوعه | بيستورده |
|---|---|---|
| `PIL` | مكتبة (`pillow`) | ٦ بوابات بصرية |
| `cv2` | مكتبة (`opencv-python`) | `check_number_pixels` · `check_photos` |
| `numpy` | مكتبة | ٧ بوابات |
| `render_v6` | **ملف في الريبو** — لازم يتضمّن في الأرشيف | `check_latin` · `check_safe_margin` |

**التركيب على أي صندوق جديد:** `pip install pillow opencv-python numpy` + `render_v6.py` جنب `gate_all.py`.

## الطقم مكتوب لحلقة واحدة بس

`gate_all` بيدوّر على شكل مجلد حلقة محدد: `sources.csv` · `card_texts.csv` · `vo/manifest.json` · `vo/` · `beats.csv`.
**وكيل السلسلة بيبني مجلده بشكل تاني خالص — وده مش خطأ حد فيهم، ده يعني الطقم مكتوب لحلقة واحدة، مش لأي حلقة.**

**الحل مش إن كل وكيل يعيد تسمية ملفاته عشان يرضي الطقم. الحل واحد من اتنين:**
1. **طبقة `adapter`** بتترجم شكل أي وكيل للشكل الداخلي.
2. **`files_exist` بمسار بديل لكل مدخل** — `sources-lines.md` بدل `sources.csv` مقبول، **بشرط إن البوابة تقرا الماركداون صح وتقول في تقريرها إنها قرأت ماركداون.**

**طقم بيشتغل على حلقة واحدة بس هو نفسه طقم مش شغال.**

## بوابة ٥٤: `check_desc_quotes_verified.py` (جديدة ٢/١)

**بتسأل:** كل اقتباس في قسم المصادر موجود في صفحة مسحوبة فعلًا؟
**مدخلها:** `desc88_fixed.json` + `audit/fetch/` + `audit/pdftext/`. **الكود:** 0 PASS · 2 MISSING · 3 FAIL · 4 COULD-NOT-RUN.

**قراراتها:**
- **قسم «الصور» بيتشال قبل الفحص** — أسماء ملفات الصور وتراخيصها مش اقتباسات.
- **الاقتباس الموصول بنقط:** كل جزء موجود، بنفس الترتيب، **ومسافة ≤ ٤٠٠ حرف** — الأجزاء المتباعدة تجميع مش اقتباس.
- **صفر صفحات مسحوبة = 4** مش 0.
- **مطابقة بدون مسافات** كخطة تانية: بتسد فجوة الليجاتشر (`ﬁ` بتطلع فراغ في `pdftotext`) وفواصل الجداول (`|` بدل مسافة).

**اختباراتها:** إيجابي على شغل معتمد — `BR9ryGyWPeI` ١٥/١٥ rc=0 · `fKfnG0fhD8k` ٧/٧ rc=0 · `PJVwov3bJtc` ٦/٦ rc=0. **سلبي** — اقتباس مختلق = rc=3.

**التغطية بعد التوسيع:** **٢٩١ من ٢٩٢** اقتباس (كانت ٢٤٣). **الإصدار الأول كان بياخد من عنوان «المصادر» لحد «الصور» — و٢٠ وصف من ٨٨ عنوان المصادر فيهم مش على سطر لوحده، فـ٤٩ اقتباس كانوا خارج الفحص.** **دلوقتي: الوصف كله، والصور بس هي اللي بتتشال (بعلامة `[photo]` أو نطاق صورة أو قسم الصور).**
**والنتيجة على الـ٨٨: ٢٨٩ متحقق · ٢ ناقص (`olrH6XcJXKI`، PDF مشوّه — `COULD-NOT-RUN` مش FAIL).**

## سلسلة إثبات الكابشن — التلاتة، من غير ASR (٢/١)

| # | الحلقة | البوابة | بتقيس إيه | اختبار إيجابي (ep41) | اختبار سلبي |
|---|---|---|---|---|---|
| أ | الماستر = الوافات | `check_master_vs_vo.py` (**جديدة**) | غلاف طاقة RMS كل ٢٥ مللي، كل واف بيتدوّر عليه جوه الماستر **بالترتيب** | **PASS · ١٣ سطر** | سطرين مبدولين → FAIL سطر ٥ · ماستر مقصوص ١٥ ث → FAIL ٧ سطور · ملف `upload_pack` (٤٢٫٨ ث) → **FAIL ١٣ من ١٣** |
| ب | الوافات = السكريبت | `check_vo_count.py` | العدد + `text_sha256` لكل سطر + `script_sha256` | **PASS · ١٣ سطر** | سطر اتغيّر → FAIL سطر ٧ · نص فاضي → rc=3 · مفيش مانيفست → rc=4 |
| ج | الكابشن ⊆ السكريبت | `check_caption_in_script.py` | كل `cap`/`sub` في `beats.csv` موجود في السكريبت | **PASS · ١٣ سطر** | سطر اتغيّر → FAIL سطر ١ · صفر كابشن → rc=4 |

**الـASR مش جزء من التلاتة — طبقة تنبيه اختيارية بس.** **والسبب إن كل غلطة النهاردة كانت في النص أو الصورة، مفيش واحدة في الصوت — والكلام هو آخر حاجة بتتراجع لأنها أصعب حاجة تتقرا.**

## `check_attribution` — التصليحات (٢/١)

**كانت بتقول على `ep88` «٤١ من ٤٨ صورة مجهولة»، والملف نضيف: ١٣ صف ترخيص، صفر فاضي، والصورة المعروضة ١٠ كلهم مرخّصين.** **تلات عيوب في القارئ:**
1. **الكروت كانت بتتعدّ صور** — `IMG_RE` بيمسك `c01.png`. اتصلح: اسم `cNN` مش صورة (زي ما `check_card_map` بيفرض). **٤٨ → ١٠.**
2. **القص والزووم بيكسروا المطابقة** — الصورة المعروضة `X_crop.jpg` وصف الترخيص `X`. اتصلح: `stem_key` بيشيل `_crop` · `_zoom` · `_v2` · `-<hash>`.
3. **عمود `file` مكان `img`** — بيلزم عمود اسمه `img`، و٣ حلقات بتسميه `file`. **اتصلح ببديل معلن:** البوابة بتقرا `file` **وبتطبع سطر في التقرير** إنها قرت `file` — البديل الصامت بيخلي البوابة تعدّي على ملف مختلف ومحدش يعرف.
4. **صفر صورة فريدة = `rc=4`** مش `rc=3` ولا `rc=0` (قاعدة ٢٠).

**النتيجة بعد التصليح:** `ep88` PASS (١٠ صور · عمود `img`) · `ep41` PASS (٦ صور · عمود `file`) · `s107` PASS · **`ep40` FAIL ١٢ من ١٥** · **`ep25` FAIL ١٦ من ٣٢** · `ep43` rc=4 (مفيش `img_sources.csv`) · حلقة كلها كروت = rc=4.
