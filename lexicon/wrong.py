# -*- coding: utf-8 -*-
import csv,re
from paths import find, need, local
DIAC=re.compile(r'[\u064B-\u0652\u0670\u0653-\u0655\u0640]')
def nz(x): return DIAC.sub('',x).replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ى','ي')
blocks={}
vl=open(need('voice_lines_s166-s190.txt'),encoding='utf-8').read()
for m in re.finditer(r'^== (s\d+)[^\n]*\n(.*?)(?=^== |\Z)',vl,re.S|re.M): blocks[m.group(1)]=m.group(2)
for fn in ['fline_manifest_s01-s165.csv','fline_manifest_s166-s190.csv']:
    p=find(fn)
    if not p: print('· manifest مش موجود، اتخطى: '+fn); continue
    for r in csv.reader(open(p,encoding='utf-8-sig')):
        if len(r)>5 and re.match(r's\d+$',r[1] or ''): blocks[r[1]]=' '.join([r[3],r[4],r[5]])
oem=open(need('oem-series-index.txt'),encoding='utf-8').read()
for b in re.split(r'─{10,}',oem):
    m=re.search(r'^\s*(\d+n) — ',b,re.M)
    if m: blocks[m.group(1)]=b
for k,fn in {'ep04':'ep04_spec.csv','ep05':'ep05_spec.csv','ep06':'ep06_spec.csv','ep07':'ep07_spec.csv','ep23':'ep23_spec.csv','ep46':'ep46_4lines_spec.csv','ep47':'ep47_4lines_spec.csv','ep23lines':'ep23_lines.txt'}.items():
    p=find(fn)
    if p: blocks[k]=open(p,encoding='utf-8-sig').read()
def find(w):
    pat=re.compile(r'(?<![\u0621-\u064A])(?:[\u0648\u0641\u0628\u0644\u0643])?(?:ال)?'+re.escape(nz(w))+r'(?![\u0621-\u064A])')
    return sorted({k for k,v in blocks.items() if pat.search(nz(v))})
rows=[
 ("طرمبة","طلمبة","الصوت والكتابة — صاحب القناة (٢٣ ديسمبر)","دستور المحتوى (بند ٣) لسه بيقول: «طرمبة على الشاشة، طلمبة في الصوت». محتاج قرار."),
 ("الطرمبة","الطلمبة","الصوت والكتابة","نفس القاعدة."),
 ("طرمبة زيت","طلمبة زيت","الصوت والكتابة","ep06 سطر ٣."),
 ("شدّاد السلسلة (الفرعية)","شداد كاتينة","صاحب القناة (٢٣ ديسمبر)","ep06 سطر ١٤."),
 ("الصمام الكهربي / كهربي","صمام كهربائي","صاحب القناة (٢٣ ديسمبر)","ep06 سطر ١٢، وكمان s108 وs118."),
 ("الرادياتير","الردياتير","صاحب القناة (٢٣ ديسمبر)","157n."),
 ("الجوان (جيم مضمومة)","جَوَان (جيم بفتحة)","صاحب القناة (٢٣ ديسمبر)","حركة أول حرف — مش الاسم نفسه."),
 ("الشمبر","الشنبر","صاحب القناة (٢٣ ديسمبر)","مش موجود في النصوص اللي عندي — الغلط في نصوص مش مرفوعة."),
 ("الكومبريسور","الكمبروسر","صاحب القناة (٢٣ ديسمبر)","مش موجود في النصوص اللي عندي."),
 ("الكاتينة (لوحدها)","كاتينة جنزير","قرار صاحب القناة ٢٣ ديسمبر","اسم أوضح وبيمنع اللبس مع سير المجرى."),
 ("الكرسي (بتاع الموتور)","قاعدة الموتور","قرار صاحب القناة ٢٣ ديسمبر + رد «قاعده» ١٦ ديسمبر","الكرسي = كرسي العربية، مش قاعدة الموتور."),
 ("دركسون","دريكسيون","صاحب القناة — تسجيل ٣ (٢٣ ديسمبر)","اتأكد من الصوت: Deepgram «Dirixion» + F1=361/F2=1698 على أول مقطع."),
 ("بوبينة","كويل","صاحب القناة (٢٣ ديسمبر) — «أنا أفضل كويل»","اتحددت «كويل» للقطعة."),
 ("الملف (بمعنى الكويل)","كويل","صاحب القناة (٢٣ ديسمبر)","«الملف» في ep06 بتشاور على صمام الزيت، مش على الكويل — سياق مختلف."),
 ("مُبَيِّنَة","كويل","صاحب القناة (٢٣ ديسمبر)","من القاموس القديم، ومش مستخدمة في سكربتاتنا."),
 ("سيور","سير","ملاحظة صاحب القناة القديمة","مش موجود في النصوص الحالية."),
 ("المحرك","الموتور","قاعدة القناة","مش موجود — الكتّاب ملتزمين."),
]
with open(local('wrong_forms.csv'),'w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f)
    w.writerow(["الشكل الغلط","الصح","مصدر التصحيح","الحلقات اللي فيها الغلط","ملاحظة"])
    for wrong,right,src,note in rows:
        key=re.split(r'\s*/\s*| \(',wrong)[0]
        eps=find(key) if 'الشمبر' not in wrong and 'الكومبريسور' not in wrong else []
        w.writerow([wrong,right,src,'، '.join(eps) if eps else 'مش لاقيه في النصوص المتاحة',note])
print(open(local('wrong_forms.csv'),encoding='utf-8-sig').read())
