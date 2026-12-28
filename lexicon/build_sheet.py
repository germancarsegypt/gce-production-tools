# -*- coding: utf-8 -*-
import csv,re
from paths import local
rows=list(csv.reader(open(local('terms_master.csv'),encoding='utf-8-sig')))[1:]
def usg(r):
    m=re.match(r'(\d+)',r[7]); return int(m.group(1)) if m else 0
def used(r):
    return bool(re.match(r'\d',r[7])) or 'الشكل الغلط' in r[7]
sel=[r for r in rows if used(r)]
sel.sort(key=lambda r:(-usg(r),r[1]))
def short(n):
    n=n or ''
    n=re.sub(r'^(⚠ الشكل ده غلط[^.]*\.\s*|🔗 نفس القطعة[^.]*\.\s*|القاموس القديم فيه[^)]*\)[^.]*\.\s*|تشكيل مقترح مني[^.]*\.\s*)+','',n).strip()
    n=re.sub(r'^صاحب القناة \(٢٣ ديسمبر\):\s*','',n)
    return (n[:80]+'…') if len(n)>80 else n
with open(local('correction_sheet.csv'),'w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f)
    w.writerow(["#","المصطلح","الشكل المشكّل المقترح","الاستخدام في سكربتاتنا","ملاحظة قصيرة","تصحيح صاحب القناة"])
    for i,r in enumerate(sel,1):
        st=r[6]; note=short(r[5])
        if st.startswith('مؤكد') or st.startswith('الاسم مؤكد'):
            note=('✅ صاحب القناة أكّده — '+note).strip() if note else '✅ صاحب القناة أكّده — مش محتاج تصحيح'
        cnt=usg(r) if usg(r) else 'الشكل الغلط مستخدم'
        w.writerow([i,r[1],r[2],cnt,note,''])
print("rows",len(sel),"| >=5:",sum(1 for r in sel if usg(r)>=5),"| محتاج تشكيل:",sum(1 for r in sel if r[2].startswith('محتاج')))
