# -*- coding: utf-8 -*-
import csv,re
from paths import local
rows=list(csv.reader(open(local('terms_master.csv'),encoding='utf-8-sig')))[1:]
def eps(r):
    s=r[7]
    if not re.match(r'\d',s): return []
    part=s.split('—',1)[1] if '—' in s else ''
    return [x.strip().rstrip('…').strip() for x in part.split('،') if x.strip()]
def usg(r):
    m=re.match(r'(\d+)',r[7]); return int(m.group(1)) if m else 0
def epstr(r):
    e=eps(r)
    return '، '.join(e[:6])+(' …' if len(e)>6 else '') if e else '—'
out=[]
# ---------- 1: ناقص تماماً ----------
s1=[r for r in rows if r[9]=='سكربتاتنا' and re.match(r'\d',r[7])]
s1.sort(key=lambda r:(-len(eps(r)),-usg(r)))
for i,r in enumerate(s1[:30],1):
    out.append(["١ — ناقص تماماً (مش في القاموس)",i,r[1],r[2] if not r[2].startswith('محتاج') else 'من غير تشكيل','الاسم الصح + تشكيله',epstr(r)])
# ---------- 2: موجود بس مش متأكد ----------
s2=[r for r in rows if r[9].startswith('قاموس') and r[6] in ('محتاج تشكيل','مقترح — محتاج مراجعة') and (re.match(r'\d',r[7]) or 'الشكل الغلط' in r[7])]
s2.sort(key=lambda r:(-len(eps(r)),-usg(r)))
for i,r in enumerate(s2[:30],1):
    if r[6]=='محتاج تشكيل':
        ours='في القاموس — من غير تشكيل'; need='التشكيل كامل'
    else:
        ours='تشكيل مقترح: '+r[2]; need='يتأكد التشكيل المقترح'
    out.append(["٢ — موجود بس مش متأكد",i,r[1],ours,need,epstr(r)])
# ---------- 3: متعارض ----------
CONF=[("الكاتينة / كاتينة جنزير","الكاتينة لوحدها ولا «كاتينة جنزير» — صاحب القناة قال إن الكاتينة هي الجنزير نفسه"),("التانك / التنك","تانك ولا تنك"),("تيربو / تربو","تيربو ولا تربو"),("الكرتير / الكارتيره","أي صيغة"),
      ("الخراط / الخراطه / خراطة","أي صيغة"),("سولينويد / سولونويد","سولينويد ولا سولونويد"),
      ("بري اجنيشن / البيري اجنيشن","أي صيغة"),("فوليومتريك ايفيشنسي / فيروماتيك ايفيشنسي","أي صيغة (غالبًا مصطلح واحد مكتوب غلط مرتين)"),
      ("الاي اي تي / الاي جي تي / الاي سي تي","أي واحد الصح"),
      ("عمود كردان / عمود كرنك / عمود كرانك","كردان وكرنك قطعتين مختلفتين — القاموس بيلخبطهم؟")]
for i,(forms,need) in enumerate(CONF,1):
    e=[]
    for f in forms.split(' / '):
        for r in rows:
            if r[1].strip()==f: e+=eps(r)
    seen=[]
    for x in e:
        if x not in seen: seen.append(x)
    out.append(["٣ — متعارض",i,forms,"أكتر من صيغة في القاموس",need,('، '.join(seen[:6]) if seen else 'مش متسمّع في نصوصنا')])
with open(local('gaps_report.csv'),'w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f)
    w.writerow(["القسم","#","المصطلح","اللي عندنا","اللي محتاجين نعرفه","في أنهي حلقة ظهر"])
    w.writerows(out)
print("S1 total",len(s1),"shown",min(30,len(s1)))
print("S2 total",len(s2),"shown",min(30,len(s2)))
print("S3 total",len(CONF))
print("rows",len(out))
