# ملفات مش متوصلة في `gate_all` — مش بوابات

اتنقلت هنا ٢٩/١٢ لأنها كانت في `gates/` ومش شغالة، والملف اللي في مجلد البوابات ومش شغال
أسوأ من ملف مش موجود.

- `check_hook3.py` — اتجاوزته `check_hook.py` (المحتوى) + `check_hook_visual.py` (الأحداث البصرية).
- `check_subject_edges.py` — واجهته بتاخد مجلد صور مش فيديو، ومغطى بـ`check_card_img.py` + `check_photos.py`.
- `check_figure_source.py` — بيفشل على أي حلقة مفيهاش `figures.json` (صور فوتو مش رسومات).
- `check_independence.py` — قاعدة وصف الحلقة مش معرّفة عندنا بوضوح.
- `check_digit_order.py` — بيفشل على s99 («سطر 18 مش في beats») — محتاج ضبط قبل التوصيل.
- `check_figure_fit.py` — بيفشل على s99 (محتوى لامس حد البوكس) — محتاج ضبط قبل التوصيل.
