#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار read_rows: صف الهيدر يتشال، وصف البيانات الحقيقي مايتشالش بالغلط."""
import sys
import maestro


class Fake(maestro.Workbook):
    def __init__(self, rows):
        self.rows = rows

    def read(self, sheet, limit=400):
        return self.rows


CASES = [
    # (اسم الحالة، الصفوف، المتوقع)
    ('هيدر + صف واحد', [['idea_id', 'status', 'scheduled_publish'],
                        ['idea-001', 'published', '2026-12-29']], 1),
    ('هيدر لوحده', [['idea_id', 'status', 'scheduled_publish']], 0),
    ('تاب فاضي', [], 0),
    ('مفيش هيدر خالص', [['idea-001', 'published', '2026-12-29'],
                        ['idea-002', 'published', '2026-12-28']], 2),
    ('هيدر عربي/بيانات عربية', [['المعرف', 'الحالة'],
                                ['idea-003', 'published']], 1),
    ('صفوف فاضية وسط البيانات', [['idea_id', 'status'], [], ['idea-004', 'blocked']], 1),
    ('هيدر snake_case مش في المفردات', [['my_custom_col', 'another_col'],
                                        ['x1', 'y2']], 1),
    ('صف بيانات كله حروف صغيرة بدون _', [['alpha', 'beta'], ['gamma', 'delta']], 2),
]

fails = 0
for name, rows, want in CASES:
    got = len(Fake(rows).read_rows('X'))
    ok = got == want
    fails += 0 if ok else 1
    print('%s %-38s got=%d want=%d' % ('PASS' if ok else 'FAIL', name, got, want))


# ---- kpi_counts: عمودين منفصلين ----
T = '2026-12-30'
PIPE = [
    ['idea_id', 'date_added', 'source', 'brand', 'title', '', 'status', '', '', '', '', 'scheduled_publish'],
    ['idea-035', '', '', '', 'x', '', 'scheduled', '', '', '', '', T],
    ['idea-036', '', '', '', 'y', '', 'published', '', '', '', '', T],
    ['idea-037', '', '', '', 'z', '', 'published', '', '', '', '', '2026-12-29'],
    ['idea-038', '', '', '', 'w', '', 'blocked', '', '', '', '', '2026-12-30T00:00:00.000Z'],
]
rows = Fake(PIPE).read_rows('PIPELINE')
sched, pub = maestro.kpi_counts(rows, T)
print('%s kpi_counts scheduled=%d want=3' % ('PASS' if sched == 3 else 'FAIL', sched))
print('%s kpi_counts published=%d want=1' % ('PASS' if pub == 1 else 'FAIL', pub))
fails += (sched != 3) + (pub != 1)

print('FAILURES:', fails)
sys.exit(1 if fails else 0)
