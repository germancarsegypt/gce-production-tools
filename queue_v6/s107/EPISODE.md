# s107 — أودي كواترو (١٩٨٠)

**النوع:** شورت عمودي ١٠٨٠×١٩٢٠ · **السلوت:** ٠٩:٠٠ · **ألماني بس:** أودي.
**الصوت:** أتشيرد من الأب — ٢١ سطر · `vo/line_001..021.wav` · مانيفست `a48a6c09787f` · إجمالي ٧٤٫٦٧ ث.
**الماستر:** `s107_short.mp4` · ٨٧٫٤٨ ث · −١٤٫١ LUFS · TP −١٫٤ · صوت/فيديو فرق −٠٫٠١.

## المصادر
1. **نيوزروم أودي أمريكا (رسمي)** — https://media.audiusa.com/releases/403
   - «The technology was then brought under the Audi banner in 1980 with the first production quattro all-wheel-drive systems»
   - «based on the fundamental traits demonstrated by the Volkswagen Iltis off-roader in the 1970s»
   - «The first quattro all-wheel-drive system used three mechanical differentials to distribute torque between the front and rear wheels»
   - «Via a vacuum-operated switch, the driver could select to lock the center differential»
   - «causing them to turn at the same speed without slip»
   - «a Torsen (short for torque-sensing) differential that automatically split power 50:50 from front to rear»
   - «This could allow up to two-thirds of the vehicle's torque to be sent to either the front or rear axle»
   - «quattro propelled Audi to numerous World Rally Championships in the 1980s»
   - «Audi offers five unique quattro technologies»
   - «Default power distribution is 40:60 front to rear, with up to 70% of power to the front wheels or up to 85% of a vehicle's power to the rear»
2. **أودي (٤٠ سنة كواترو)** — https://www.audi.com/en/images/detail/40-years-40-figures-40-images-fascinating-facts-and-tales-about-audi-s-quattro-technology-95803
   - «The winter of 1976/77 is when the idea of developing the quattro technology came about at Audi… On the snow-covered roads, the military all-terrain vehicle developed at Audi impressively demonstrated the potential of its all-wheel drive.»

## السطور (٢١)
الهوك: سؤال ← رفض ← «بس». **السطر ٣ اتغيّر بصوت الأب في ٢٩/١٢** (كان «عربية عادية، بس العجل الأربعة بيشدوا مع بعض.») وبقى «بس العجل الأربعة بيشدوا مع بعض، والعربية عادية.» — الكابشن على الشاشة اتحدّث معاه.

## الصور
٥ عناصر افتتاحية/رسومات: `fig1_diffs.mp4` · `fig2_torsen.mp4` · `fig3_split.mp4` · `fig4_snow.mp4` · `fig5_timeline.mp4` — **فيديو مش صور**، وده تصميم الافتتاحية.

## نواقص معروفة (٢٩/١٢)
- مفيش `text_boxes.json` (الرندرر مش بيطلّعه) → `check_text_overlap` و`check_wrap` مش قادرين يفحصوا.
- مفيش `sources.csv` — المصادر فوق موجودة في `fline/s107/sources.txt` ومحتاجة تتحول لسطر لكل سطر.
- `vo/transcripts.json` فيه ٢٠ مدخل لـ٢١ سطر (سطر ١٢ ناقص).

## تعديل ٢٩/١٢ — رسمة التفاضليات
`fig1_diffs` (ورسمته المصدر `draw_s107_v2.py` + المتحرك `draw_s107_anim.py`) **مستخدم في s107 بس** — اتأكدت بـgrep على كل مجلدات الحلقات (`beats.csv` · `opening.json` · `shots.csv` · `figures.json`)، فمفيش حلقة تانية (منشورة أو لأ) اتأثرت.

**اللي اتغيّر:** اتضافت تسميتين «المحور الأمامي» و«المحور الخلفي» جنب العجلتين في الصف الأمامي والخلفي. قبلها كان الشكل بيتقرا كأن كل تفاضلي ليه عجلتين؛ بعده بيقرا: محور → تفاضلي → محور.
**والشريط السفلي** (`l1/l2/l3` اللي كان الرندرر بيرسمه تحت الكارت) اتشال من `render_short.py` — الكابشن فوق بيقول الجملة كاملة والتسمية تحته تكرار.

## تعديل ٢٩/١٢ (٢) — سطر ٤: «دائمة» اتشالت
**السطر القديم:** «أودي نزّلتها في التمانينات، وكانت أول أنظمة دفع رباعي **دائمة** في تاريخها.»
**السطر الجديد (صوت الأب، ٥٫٤٠ ث):** «أودي نزّلتها في التمانينات، وكانت أول دفع رباعي **إنتاجي** في تاريخها.»

**ليه:** المصدر بيقول `the first production quattro all-wheel-drive systems` — **«إنتاجية» مش «دائمة»**، وكلمة `permanent` مش موجودة في الصفحة كلها (بحث في النص الكامل: صفر). و«دائمة» مصطلح فني (permanent AWD) مش في المصدر، فاتشالت.

**التمانينات نفسها مسنودة:** `brought under the Audi banner in 1980` — و١٩٨٠ أول سنة في التمانينات.
**و«في تاريخها» مقصودة:** الاقتباس بيقول `under the Audi banner` — يعني أول واحد عند أودي، مش أول واحد في العالم.

**الدرس:** البوابة عدّت السطر لأن «دائمة» مش في `terms_ar.txt`. القايمة بتقيس الكلمات اللي فيها، مش الكلمات اللي المفروض تكون.
