# فهرس أدوات الصور — مكان واحد

كل أداة صور في الشجرة، مدخلاتها، وأمرها. المسارات نسبية لجذر `/workspace/gce`.

| الأداة | المدخلات | الأمر | الاستخدام الصح |
|---|---|---|---|
| `tools/enhance.py` | صورة | `python3 tools/enhance.py IN --out OUT [--mode auto\|text\|plain] [--width 1920]` | **الأمر الواحد.** auto: يشوف فيه نص/أرقام بـtesseract → text، وإلا plain |
| `tools/upscale.py` | صورة | `python3 tools/upscale.py IN OUT --scale 2 [--mode hero\|bg]` | PULSE (MIT) افتراضي · hero للنص · bg لـReal-ESRGAN + blur على أي نص |
| `tools/compare_digits.py` | صورتين | `python3 tools/compare_digits.py BEFORE AFTER [--expect N]` | يقص صندوق الرقم من «قبل» ويقارن نفس المكان في «بعد». rc=0 زي ما هو · rc=3 اتغير · rc=4 الاختبار مش صالح |
| `tools/dump_frames.py` | مجلد حلقة | `python3 tools/dump_frames.py queue_v6/s108 --out DIR --cards 4 --openings 2` | فريمات PNG ١٩٢٠×١٠٨٠ من نفس كود الرندرر |
| `tools/check_libs.py` | — | `python3 tools/check_libs.py --all` أو `--episode queue_v6/ep88` | أي مسار في فهرس مكتبة مش موجود = **rc=1 فشل** · مسار ميت = rc=2 |
| `tools/upscale_edsr.py` | صورة | `python3 tools/upscale_edsr.py IN OUT` | EDSR/ESPCN (cv2 dnn_superres) — بديل لو PULSE وقعت. مش بيخترع |
| `tools/rrdbnet.py` | — | يُستدعى من `enhance.py` | Real-ESRGAN بـtorch. **خلفيات بس** — على نص/رقم ممنوع |
| `tools/car_grade.py` | صورة | `python3 tools/car_grade.py in.jpg out.jpg [--crop …]` | تدريج ألوان العربية |
| `tools/treat.py` | صورة | `python3 tools/treat.py …` | معالجة صور المكتبة |
| `tools/pix.py` | صورة | `python3 tools/pix.py …` | قص/تلميع سريع |
| `tools/tools_smart_crop.py` | صورة | `python3 tools/tools_smart_crop.py …` | قص ذكي (موصول في render_v6 لصور الفوتو) |
| `tools/tools_disc_dark.py` | كليب | `python3 tools/tools_disc_dark.py …` | تدوير القرص مرة واحدة → assets/beat-disc-dark.mp4 |
| `tools/blur_plate.py` | مجلد صور | `python3 tools/blur_plate.py SRC OUT` | **بايظة — ممنوع في أي خط** (FLAWS.md: صناديق غلط، لوحة ظاهرة واكصدام متغطي) |
| `image_card.py` (في الجذر) | صورة | `python3 image_card.py IMG OUT.mp4 SEC` | شوت صورة على الكريمي. **مكانه الجذر** لأن `ep23/build_photo.py` بيناديه بمسار مطلق |
| `figbox.py` (في الجذر) | — | يُستورد من `draw_s107_anim.py` / `draw_s108_anim.py` | مستطيلات/صناديق الرسم |
| `tools/audio_qc.py` · `tools/voice_qc.py` · `tools/vo_manifest.py` | صوت | — | بوابات الصوت |

## الموديلات (`tools/models/`)
- `2x_pulse.onnx` · `4x_pulse.onnx` — Phips/PULSE، MIT (`LICENSE_PULSE`). **المحرك الافتراضي للنص والأرقام.**
- `EDSR_x2.pb` · `ESPCN_x2.pb` — OpenCV dnn_superres. بديل.
- `RealESRGAN_x4plus.pth` — **خلفيات بس**. اتشال من خانة النص بقرار محمد (حروف مخترعة على علب BOSCH، استيكرات ليكوي مولي بقت خربشة).
- NERVE: **مش مسطبة** — اتشالت من الخط (مفيش ملف ترخيص).

## قواعد ثابتة
1. أي صورة فيها نص أو رقم → PULSE أو EDSR. **ممنوع** Real-ESRGAN وأي أداة توليدية.
2. اختبار أي أداة جديدة: صورة فيها رقم → تحسين → `compare_digits.py`. لو الرقم اتغير، الأداة `plain` بس.
3. `text` ممنوع فيه أي أداة بتخترع. `plain` = أحسن أداة متاحة.
4. أي مسار في فهرس مش موجود = فشل، مش تحذير.
