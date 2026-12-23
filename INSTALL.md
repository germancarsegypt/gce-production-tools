# التركيب من الصفر — دليل تنفيذ لإنستنت

الملف ده مكتوب لإنستنت تاني يقراه وينفّذه على جهاز نضيف، مش لواحد بيقرا ويستنتج.

**طريقة الاستخدام:** نفّذ الخطوات بالترتيب. كل خطوة عليها علامة:

- **[بوت]** — الإنستنت ينفّذها لوحده. الأمر جاهز للنسخ.
- **[عمر]** — محتاجة صاحب الجهاز شخصياً (تسجيل دخول، كود على الموبايل، دفع، موافقة).

كل خطوة ليها **المتوقع**: لو الناتج مختلف، متكملش للخطوة اللي بعدها، اقرا قسم «لو وقع» في الآخر.

---

## ١. المتطلبات

| الحاجة | النسخة | ليه |
|---|---|---|
| بايثون | ٣.٩ أو أحدث (اتجرّب على ٣.١٠) | كل السكريبتات بايثون عادي |
| ffmpeg + ffprobe | ٦ أو أحدث، **مبني بـlibass** | من غيره الكابشن العربي مش بيترسم |
| Pillow · opencv-python · numpy | أي نسخة حديثة | الكروت وتحليل الفريمات |
| خطوط Noto | `fonts-noto-core` + `fonts-noto-kufi-arabic` | العربي على الشاشة |
| tesseract + `ara` | اختياري، للـOCR بس | `ocr_check.py` و`caption_check.py` |
| مساحة قرص | ١.٣ ميجا للكود + ~١٠ جيجا لدفعة ١٠٠ شورت | الشورت ٥٦ ثانية ≈ ٢٣ ميجا، والدفعة بتحتاج مدخلات ومخرجات مع بعض |

---

## ٢. الخطوات

### الخطوة ١ — باكجات النظام · [بوت]

```sh
sudo apt-get update
sudo apt-get install -y ffmpeg fonts-noto-core fonts-noto-kufi-arabic
# اختياري، للـOCR بس:
sudo apt-get install -y tesseract-ocr tesseract-ocr-ara
```

**المتوقع:** الأمر يخلص بكود ٠. لو ظهر `Unable to locate package fonts-noto-kufi-arabic`، شيله من السطر وكمّل: الخط الأساسي اللي السكريبتات بتستخدمه هو `NotoSansArabic-Bold` وجاي من `fonts-noto-core`.

### الخطوة ٢ — باكجات بايثون · [بوت]

```sh
python3 -m pip install --upgrade pip
python3 -m pip install numpy opencv-python-headless pillow
```

**المتوقع:** `Successfully installed` مع أسماء التلاتة.

### الخطوة ٣ — الكود · [بوت]

```sh
git clone https://github.com/germancarsegypt/gce-production-tools.git
cd gce-production-tools
```

**المتوقع:** فولدر فيه `tools/` و`gates/` و`pipeline/` و`lexicon/` و`docs/` و`n8n/`، و`README.md` و`INSTALL.md` و`ACCOUNTS.md`.

### الخطوة ٤ — تأكيد إن البيئة كاملة · [بوت]

```sh
ffmpeg -version | head -1
ffmpeg -filters | grep -q subtitles && echo "libass: ok" || echo "libass: ناقص"
python3 -c "import cv2, numpy, PIL; print('python deps: ok')"
fc-list | grep -ci "Noto.*Arabic"
```

**المتوقع:** سطر نسخة ffmpeg، و`libass: ok`، و`python deps: ok`، ورقم أكبر من صفر في آخر سطر (إحنا عندنا ٥٣). لو `libass: ناقص`، وقف: الكابشن العربي مش هيترسم.

### الخطوة ٥ — تأكيد إن الأدوات نفسها شغالة · [بوت]

```sh
python3 gates/test_gate.py
python3 tools/video_qc.py --self-test
```

**المتوقع:** `PASS: every case behaved` من الأول، و`PASS: the stutter check separates clean from padded` من التاني. الاتنين بياخدوا ثواني. لو الأول فشل، البوابة اتعدّلت غلط — متكملش.

### الخطوة ٦ — الحسابات · [عمر] ثم [بوت]

افتح `ACCOUNTS.md` ونفّذه بالترتيب. الحسابات اللي فيها تحقق بموبايل أو موافقة بيدوية عليها علامة **[عمر]**، والباقي **[بوت]**.

**المتوقع قبل ما تكمل:** الحسابات اللي عليها [بوت] جاهزة، واللي عليها [عمر] قال إنها خلصت.

### الخطوة ٧ — أول رندر حقيقي · [بوت]

```sh
mkdir -p queue/test/vo
# حط cards.csv وvo/*.wav وvo/durations.csv في الفولدر، أو استخدم حلقة موجودة
python3 tools/render30.py queue/test
```

**المتوقع:** `out/test_final.mp4`، مقاسه ١٩٢٠×١٠٨٠، ٣٠ فريم/ثانية، وصوته حوالين -14 LUFS. اتأكد بالأمر ده:

```sh
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate -of default=nw=1 out/test_final.mp4
python3 tools/video_qc.py --file out/test_final.mp4 --warn
```

**المتوقع:** `1920x1080` و`30/1`، والـQC يطلع `ok` أو `FIX` بأسباب مفهومة.

---

## ٣. الأدوات — الأمر والمدخلات والمخرجات

كل الأوامر من جوه فولدر الريبو. كلها **[بوت]**.

| # | الأداة | الأمر | المدخلات | المخرجات |
|---|---|---|---|---|
| ١ | `tools/image_card.py` | `python3 tools/image_card.py --image part.jpg --out card.mp4 --line "فلتر الزيت المسدود" --line "بيخنق الموتور"` | صورة + سطر أو أكتر | mp4 ١٠٨٠×١٩٢٠ |
| ٢ | `tools/batch_cards.py` | `python3 tools/batch_cards.py --manifest cards.tsv --image-root ./images --out-dir ./out` | TSV + فولدر صور | كروت mp4 + تقرير |
| ٣ | `tools/render30.py` | `python3 tools/render30.py queue/ep24` | `cards.csv` + `vo/` | `out/<name>_final.mp4` |
| ٤ | `tools/card_styles.py` | مكتبة | نص + ستايل | صور كارت |
| ٥ | `tools/card_title.py` | مكتبة | عنوان + ستايل | خلفية + موضع العنوان |
| ٦ | `tools/card_words.py` | مكتبة | كلمات + توقيت | كارت كلمة بكلمة |
| ٧ | `tools/card_fonts.py` | مكتبة | نص | الخط الصح (fallback لاتيني) |
| ٨ | `tools/card_verify.py` | `python3 tools/card_verify.py --video card.mp4 --at 1.0 --title "فلتر الزيت"` | فيديو + النص المتوقع | تقرير بكسل، خروج ١ لو مش مطابق |
| ٩ | `tools/caption_check.py` | `python3 tools/caption_check.py --video x.mp4 --manifest caps.tsv` | فيديو + النص | نسبة التطابق |
| ١٠ | `tools/ocr_check.py` | `python3 tools/ocr_check.py --image card.png --expect "فلتر الزيت"` | صورة + النص | نسبة القراءة |
| ١١ | `tools/video_qc.py` | `python3 tools/video_qc.py --dir ./out --workers 4 --out qc.json` | فولدر | `qc.json` + خروج ٠/٣ |
| ١٢ | `tools/audio_fix.py` | `python3 tools/audio_fix.py scan --in ./videos --out report.json` | فولدر | تقرير أو نسخ مصلحة |
| ١٣ | `tools/fix_all.py` | `python3 tools/fix_all.py --in ./videos --out ./fixed --dry-run` | فولدر | إيصال + نسخ مصلحة |
| ١٤ | `tools/repair_batch.py` | `python3 tools/repair_batch.py scan --in ./videos --out list.json` | فولدر | قائمة المكسور |
| ١٥ | `tools/gate_freeze.py` | `python3 tools/gate_freeze.py ./out --json` | فولدر أو ملف | تقرير الجمود |
| ١٦ | `tools/motion_fix.py` | `python3 tools/motion_fix.py scan --in ./videos` | فولدر | تشخيص بس |
| ١٧ | `tools/upscale.py` | `python3 tools/upscale.py run --in ./images --out ./up --target 1080` | صور | صور مكبّرة |
| ١٨ | `tools/classify_images.py` | `python3 tools/classify_images.py --in ./images --out ./sorted` | فولدر صور | فولدرات مصنفة |
| ١٩ | `tools/watermark_scan.py` | `python3 tools/watermark_scan.py --in ./images` | فولدر صور | الصور اللي عليها ماركة |
| ٢٠ | `tools/archive_audit.py` | `python3 tools/archive_audit.py --video old.mp4` | فيديو | تقرير كابشنات |
| ٢١ | `gates/caption_spellcheck.py` | `python3 gates/caption_spellcheck.py --text "الطلمبة بتتبرد بالبنزين"` | نص | خروج ١ لو فيه كلمة محجوبة |
| ٢٢ | `gates/test_gate.py` | `python3 gates/test_gate.py` | لا شيء | `PASS` |
| ٢٣ | `pipeline/caption_ar.py` | `python3 pipeline/caption_ar.py --video in.mp4 --out out.mp4` | فيديو | فيديو بكابشن |
| ٢٤ | `pipeline/ar_lex.py` | مكتبة | نص ASR | نص مصحّح |
| ٢٥ | `pipeline/silence_cut.py` | `python3 pipeline/silence_cut.py --in video.mp4 --out cut.mp4` | فيديو | فيديو مقصوص |

---

## ٤. المتغيرات وأي حساب أو مفتاح

**مفيش أي مفتاح ولا توكن ولا حساب مطلوب لتشغيل أي أداة من الـ٢٥.** مفيش `.env` في الريبو.

المتغيرات الاختيارية:

| المتغير | بيأثر على | الافتراضي |
|---|---|---|
| `GCE_LOGO` | مسار اللوجو في الكارت | `assets/logo_black.png` |
| `GCE_OUT` | مكان الفايل النهائي | `out/` |
| `TESSDATA_PREFIX` | ملفات tesseract | مسار النظام |

لو احتجت مفتاح لخدمة خارجية، بيتحط في متغير بيئة على الجهاز أو في Credentials بتاع الخدمة — **مش في ملف جوه الريبو**. `.gitignore` بيمنع `.env` و`*.key` و`*.pem` و`*secret*` من الكوميت.

---

## ٥. لو وقع — أكتر ٣ مشاكل متوقعة

**١) العربي بيطلع مربعات أو حروف مقطّعة · [بوت]**
```sh
ffmpeg -filters | grep subtitles          # لازم يطلع سطر
fc-list | grep -i "Noto Sans Arabic"      # لازم يطلع سطر
sudo apt-get install -y fonts-noto-core
```
لو الاتنين موجودين وبرضه مربعات: اسم الخط في السكريبت لازم يطابق اللي `fc-list` بيطلعه بالظبط.

**٢) الماسترينج بيفشل بـ`input_i=-inf` · [بوت]**
معناه سطر صوت صامت تماماً، وloudnorm بيرفض يشتغل عليه. السلوك الصح: السكريبت بيطبع `WARN` وبيتخطى الماسترينج ويكمّل. **متصلحهاش بإضافة صوت للملف** — السطر الصامت بيتصلح من مصدره.

**٣) الـOCR بيرجع نص فاضي أو صفر · [بوت]**
```sh
tesseract --list-langs | grep ara
```
لو مفيش `ara`، سطّب `tesseract-ocr-ara`. ولو موجود: الـOCR مؤشر مش حكم — بنقيس ٤ قراءات كاملة من ١٠ للعربي. الحكم النهائي عند `card_verify.py` لأنه بيقارن بكسل مش بيقرا حروف.

**ملاحظة أداء:** على جهاز بنواة واحدة، `--workers 4` أبطأ من `--workers 1`. اتقاس عندنا.
