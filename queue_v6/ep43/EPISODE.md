# ep43 — «عمره ما بيتغير»

**الموضوع:** من بنك المواضيع — «اللي عمل الفتيس بيقول رقم، واللي عمل العربية بيقول رقم»، بمرسيدس + ZF.
**السلوت:** ١٩:٠٠ · طويل ١٩٢٠×١٠٨٠ · **٢١ سطر** · كل سطر ≤ ١٣ كلمة.
**مفيش أرقام في الصوت:** ٤٠٬٠٠٠ ميل · ٤ سنين · ١٥٠٬٠٠٠ كم · موديل ٢٠١٠ — كلهم على الكروت.

## المصدر ١ — مرسيدس (الجدول الأمريكي)

**الاسم الدقيق:** Mercedes-Benz USA, Maintenance Booklet, **MY2010** — يعني جدول **السوق الأمريكي موديل ٢٠١٠**، مش جدول مصر.
**الصفحة:** ٢٥ المطبوعة، عنوانها «Service at 40,000 miles or 4 years».
**الصف:** «Automatic transmission - oil and filter change».

**الأعمدة اللي شفتها بعيني في الصفحة (١٢ عمود):** C-Class · CL-Class · CLS-Class · E-Class · G-Class · GL-Class · GLK-Class · M-Class · R-Class · S-Class · SL-Class · SLK-Class.
**التأشير:** الصف متعلّم في **الـ١٢ عمود كلهم** — راجعت الصفحة كصورة بعد استخراج النص، مش اعتمادًا على النص المسحوب.
https://www.mbusa.com/vcm/MB/DigitalAssets/pdfmb/maintenancebooklets/MY10-Maintenance-Booklet.pdf

## المصدر ٢ — ZF (ورقة منتج)

Product Data Sheet **ZF LifeguardFluid 8**، تاريخ ٢٠٢١-٠٧-١٩. تلات جمل، وكلهم في السكربت:
1. «ZF automatic transmissions are generally filled with lifetime oil.»
2. «In principle, an oil change is only necessary when repairs are carried out.»
3. «However, due to the many factors influencing the service life of transmissions in individual operation, ZF recommends an oil change after 150,000 km for its transmissions.»
4. «In operating conditions with high temperatures and loads, or with unknown vehicle use in the past, it can make sense to change the transmission oil at shorter intervals.»
https://aftermarket.zf.com/lubricants-datasheets/lifeguardfluid-8/pds_zf_lifeguardfluid_8_en_20170920.pdf

**تعديل ٢٩/١٢ (طلب الأب):** السطر القديم «مفيش جدول فيهم قال متغيّرش» كان **غلط** — ورقة ZF نفسها بتقول إن التغيير مش لازم غير مع الإصلاحات. اتشال، ودخلت الجملة نفسها في السطر ٧ وفي السطر ١٦، والسطر ٢٠ بيقفل على «السؤال مش بيتغير ولا لأ، السؤال إمتى».

## الحكم

- `source_gate --check-http --verify-quote`: **٢١/٢١** — كل اقتباس موجود في الصفحة المسحوبة حيًّا.
- `test_source_gate_negative.py`: كل الحالات PASS، ومنها حالة PDF جديدة.
