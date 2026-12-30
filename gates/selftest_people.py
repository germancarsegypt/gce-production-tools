#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار كاشف الوشوش — موجب وسالب، على ملفات ثابتة.

السالِب: جنوط W221 (الهار كان بيقراها وش — كشف كاذب اتأكدت منه بعيني).
الموجِب: بورتريه ملك عام + وش ١٢٠px جوه كادر ١٩٢٠.

    python3 gates/selftest_people.py     # كود الخروج ٠ = كل الحالات صح
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_photos as cp  # noqa: E402

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "testdata")

CASES = [
    ("wheel1.jpg", 0, "جنط — لازم صفر"),
    ("wheel2.jpg", 0, "جنط — لازم صفر"),
    ("portrait_pd.jpg", 1, "بورتريه — لازم وش"),
    ("face_120px.jpg", 1, "وش ١٢٠px — لازم وش"),
]


def main():
    ok = True
    for name, want, why in CASES:
        p = os.path.join(D, name)
        if not os.path.exists(p):
            print("FAIL %-18s الملف مش موجود: %s" % (name, p))
            ok = False
            continue
        got = cp.people_hits(p)
        good = (got >= want) if want else (got == 0)
        print("%s %-18s ناس=%d (المطلوب %s) — %s"
              % ("PASS" if good else "FAIL", name, got,
                 "صفر" if want == 0 else "≥%d" % want, why))
        ok = ok and good
    print("كل الحالات صح" if ok else "فيه حالات فاشلة — الكاشف مش معاير")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
