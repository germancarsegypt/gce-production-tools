# -*- coding: utf-8 -*-
import csv,re,json
from master import usage, nz, wronghits
from vow_add import V
from vow3 import V3
from vow4 import V4
from paths import local
from vow5 import V5
from locked import LOCKED, NEW, SRC as LSRC, ST as LST
from locked2 import LOCKED2, RENAME, NEW2
MARKS={'\u064E':'فتحة','\u064F':'ضمة','\u0650':'كسرة','\u0651':'شدة','\u0652':'سكون'}
RISKY=set('جقك')
def initial(vow):
    if not vow or vow.startswith('محتاج'): return '—'
    v=vow.split('/')[0].strip()
    if v.startswith('ال'): v=v[2:]
    m=re.match(r'([\u0621-\u064A])([\u064B-\u0652])?', v)
    if not m: return '—'
    l,k=m.group(1),m.group(2)
    return f"{l}{k or ''} — {MARKS.get(k,'بدون حركة')}"+(' ⚠' if l in RISKY else '')
def joinform(plain,vow):
    parts=[x.strip() for x in plain.split('/')]
    if not any(' ' in x for x in parts): return '—'
    if plain.strip()=='شداد كاتينة': return vow.replace(' ','')
    return 'محتاج تأكيد'

WRONGMAP={'طرمبه':'طلمبة','المانيفولد':'مانفول','المانيفول':'مانفول','المانفل':'مانفول','طقم شمبر':'طقم شنبر','كومبريسور':'كمبروسر','الرادياتير':'ردياتير','الشمبر':'شنبر'}
def wrongwarn(plain):
    for w,c in WRONGMAP.items():
        if w in plain: return f'⚠ الشكل ده غلط — الصح: «{c}» (صاحب القناة). '
    return ''
d=json.load(open(local('dict.json')))
tk=list(csv.reader(open(local('tashkeel.csv'),encoding='utf-8-sig')))[1:]
tkmap={}
for r in tk:
    k=nz(r[0].split('/')[0].strip()); tkmap[k]=r
    if k.startswith('ال'): tkmap.setdefault(k[2:],r)
vmap={}
for k in V:
    kk=nz(k); vmap[kk]=k
    if kk.startswith('ال'): vmap.setdefault(kk[2:],k)
def fixal(vow,plain):
    if not plain.startswith('ال') and vow.startswith('ال'): return vow[2:]
    return vow
A="مؤكد — صاحب القناة (اسم وتشكيل)"; B="الاسم مؤكد — التشكيل مقترح"; C="مقترح — محتاج مراجعة"; N="محتاج تشكيل"

rows=[]; seen=set()
for t in d:
    plain=t['term'].strip(); key=nz(plain.split('/')[0].strip())
    seen.add(key)
    u,h=usage(plain.split('/')[0].strip())
    if key in tkmap:
        r=tkmap[key]; vow,st,note=fixal(r[1],plain),r[3],r[2]
    elif key in vmap:
        vow,st,note=fixal(V[vmap[key]],plain),C,'تشكيل مقترح مني — محتاج مراجعة صاحب القناة.'
    elif plain.strip() in V3:
        vow,st,note=V3[plain.strip()],C,'تشكيل مقترح مني — محتاج مراجعة صاحب القناة.'
    elif plain.strip() in V4:
        vow,st,note=V4[plain.strip()],C,'تشكيل مقترح مني — محتاج مراجعة صاحب القناة.'
    elif plain.strip() in V5:
        vow,st,note=V5[plain.strip()],C,'تشكيل مقترح مني — محتاج مراجعة صاحب القناة.'
    else:
        vow,st,note='محتاج تشكيل',N,''
    eps=[]
    if u:
        _,eps=usage(plain.split('/')[0].strip())
    if u: ev=f"{u} مرة — "+'، '.join(sorted(eps)[:8])+(' …' if len(eps)>8 else '')
    else:
        wh=wronghits(plain.split('/')[0].strip())
        ev=('مش متسمّع صح — الشكل الغلط في: '+'، '.join(wh[:6])) if wh else 'مش في نصوصنا'
    src='القاموس المدمج'+((' — '+t['status'].replace('مسموع','').strip(' ()')) if 'قاموس صاحب القناة' in t['status'] else '')
    if key in tkmap and tkmap[key][3]==A: src='صاحب القناة (٢٣ ديسمبر)'
    rows.append([plain,vow,note,st,ev,t['heard'],src,t['meaning'][:120],t['sys'],t['en']])
for r in tk:
    key=nz(r[0].split('/')[0].strip())
    if key in seen or (key.startswith('ال') and key[2:] in seen): continue
    u,eps=usage(r[0].split('/')[0].strip())
    if u: ev=f"{u} مرة — "+'، '.join(sorted(eps)[:8])
    else:
        wh=wronghits(r[0].split('/')[0].strip())
        ev=('مش متسمّع صح — الشكل الغلط في: '+'، '.join(wh[:6])) if wh else 'مش في نصوصنا'
    rows.append([r[0],r[1],r[2],r[3],ev,'','سكربتاتنا/صاحب القناة','','',''])

PAIR={
"الكرسي / كراسي الموتور":"الكُرْسِي / كَرَاسِي المُوتُور",
"شاسيه / شاسيهات":"شَاسِيه / شَاسِيهَات",
"بار / ميجا باسكال":"بَار / مِيجَا بَاسْكَال",
"ترصيص / استعداد جنوط":"تَرْصِيص / اِسْتِعْدَاد جُنُوط",
"فخدة / رفرف داخلي":"فَخْدَة / رَفْرَف دَاخِلِي",
"مقاس 020 / 030 / 040":"مَقَاس 020 / 030 / 040",
"الثلاثه سلندر / الثلاث سلندر":"الثَّلَاثَة سْلِنْدَر / الثَّلَاث سْلِنْدَر",
}

DECISION={
"كويل":"قرار صاحب القناة ٢٣ ديسمبر: القطعة اسمها «كويل» — «بوبينة» و«الملف» و«مُبَيِّنَة» أشكال غلط.",
"كاتينة جنزير":"قرار صاحب القناة ٢٣ ديسمبر: الاسم المعتمد «كاتينة جنزير» — «الكاتينة» لوحدها متستخدمش.",
"قاعدة الموتور":"قرار صاحب القناة ٢٣ ديسمبر: الاسم المعتمد «قاعدة الموتور» — «الكرسي» متستخدمش للموتور.",
}
def hnum(x):
    try: return int(x)
    except: return 0
def unum(x):
    m=re.match(r'(\d+)',x); return int(m.group(1)) if m else 0

# ---------- merge variants + dedupe ----------
CANON=dict(RENAME)
CANON.update({'المانيفولد':'مانفول','المانيفول':'مانفول','المانفل':'مانفول','المانفل (المانيفولد)':'مانفول','كاتينه جنزير':'كاتينة جنزير','فلتر الهواء':'فلتر الهوا','الاكتان':'الاوكتان','بوبينة':'كويل','بوبينة / ملف':'كويل','الملف':'كويل','مُبَيِّنَة':'كويل','المُبَيِّنَة (الكويل)':'كويل'})
COIL={'كويل','بوبينة','ملف','بوبينة / ملف','مُبَيِّنَة','المُبَيِّنَة (الكويل)','الملف','بوبينة / ملف'}
PRI={'مؤكد — صاحب القناة (اسم وتشكيل)':0,'الاسم مؤكد — التشكيل مقترح':1,'مقترح — محتاج مراجعة':2,'غير مؤكد — مقترح':2,'محتاج تشكيل':3}
def srcclean(src,st):
    if 'تسجيل' in src: return src
    if st.startswith('مؤكد') or st.startswith('الاسم مؤكد'): return 'صاحب القناة (٢٣ ديسمبر)'
    if src.startswith('سكربتاتنا'): return 'سكربتاتنا'
    if 'قاموس صاحب القناة' in src: return 'قاموس مدمج + قاموس صاحب القناة'
    return 'قاموس مدمج'
groups={}; canon_note={}
for r in rows:
    plain=r[0].strip()
    if plain in CANON:
        canon_note.setdefault(CANON[plain],set()).add(plain)
    plain=CANON.get(plain,plain)
    r[0]=plain
    if st:=r[3]: r[3]='مقترح — محتاج مراجعة' if st=='غير مؤكد — مقترح' else st
    k=nz(plain.split('/')[0].strip())
    groups.setdefault(k,[]).append(r)
merged=[]
for k,g in groups.items():
    if len(g)==1:
        r=g[0]
    else:
        g=sorted(g,key=lambda r:PRI.get(r[3],9))
        base=list(g[0])
        for r in g[1:]:
            if base[1].startswith('محتاج') and not r[1].startswith('محتاج'): base[1]=r[1]
            notes=[]
            for x in (base[2],r[2]):
                x=(x or '').strip()
                if x and x not in notes: notes.append(x)
            base[2]=' · '.join(notes)
            if hnum(r[5])>hnum(base[5]): base[5]=r[5]
            if unum(r[4])>unum(base[4]): base[4]=r[4]
            if not base[7] and r[7]: base[7]=r[7]
        base[6]=g[0][6]
        r=base
    if r[0].strip() in canon_note:
        vs=' · '.join(sorted(canon_note[r[0].strip()]))
        r[2]=('القاموس القديم فيه أكتر من شكل لنفس المصطلح ('+vs+') — اتدمجوا في صف واحد. '+(r[2] or '')).strip()
    _k=r[0].strip()
    _k=_k if _k in LOCKED else (_k.split('/')[0].strip() if _k.split('/')[0].strip() in LOCKED else None)
    if _k and _k in LOCKED:
        vv,nn=LOCKED[_k]
        r[1]=vv; r[3]=LST; r[2]=nn; r[6]='صاحب القناة — تسجيل ٢٣ ديسمبر'
    _k2=r[0].strip()
    _k2=_k2 if _k2 in LOCKED2 else (_k2.split('/')[0].strip() if _k2.split('/')[0].strip() in LOCKED2 else None)
    if _k2:
        vv,nn,stt=LOCKED2[_k2]
        r[1]=vv; r[3]=stt; r[2]=nn; r[6]='صاحب القناة — تسجيل ٢ (٢٣ ديسمبر)'
    if r[0].strip()=='كويل':
        r[1]='كُويْل'; r[3]='الاسم مؤكد — التشكيل مقترح'
        r[2]='صاحب القناة (٢٣ ديسمبر): القطعة اسمها «كويل». الأشكال القديمة: بوبينة · الملف · مُبَيِّنَة (الأخيرة من القاموس القديم ومش مستخدمة في سكربتاتنا).'
    if r[0].strip() in PAIR: r[1]=PAIR[r[0].strip()]
    if r[0].strip() in DECISION:
        d=DECISION[r[0].strip()]
        if d not in (r[2] or ''): r[2]=(d+' · '+(r[2] or '')).strip(' ·')
    r[6]=srcclean(r[6],r[3])
    merged.append(r)
rows=merged
have={r[0].strip() for r in rows}
for n in NEW+NEW2:
    if n[0] not in have: rows.append(n)

rows.sort(key=lambda r:(-unum(r[4]),-hnum(r[5]),r[0]))
with open(local('terms_master.csv'),'w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f)
    w.writerow(["#","المصطلح","الشكل المشكّل","حركة أول حرف","اللزق للصوت","ملاحظة","الحالة","في نصوصنا؟","مرات السماع عند المصدر","المصدر","المعنى","المنظومة","English"])
    for i,r in enumerate(rows,1):
        plain,vow,note,st,ev,heard,src,mean,sys,en=r
        if st=="غير مؤكد — مقترح": st="مقترح — محتاج مراجعة"
        note=wrongwarn(plain)+note
        w.writerow([i,plain,vow,initial(vow),joinform(plain,vow),note,st,ev,heard,src,mean,sys,en])
from collections import Counter
print("rows",len(rows))
print(Counter(r[3] for r in rows))
print("voweled filled:",sum(1 for r in rows if r[1] and not r[1].startswith('محتاج')))
print("used in our scripts:",sum(1 for r in rows if not r[4].startswith('مش')))
