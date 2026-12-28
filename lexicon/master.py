# -*- coding: utf-8 -*-
import csv,re,json,os
from paths import find, need, local
DIAC=re.compile(r'[\u064B-\u0652\u0670\u0653-\u0655\u0640]')
def nz(x): return DIAC.sub('',x).replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ى','ي').replace('ة','ه')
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
def usage(term):
    st=nz(term).strip()
    if st.startswith('ال'): st=st[2:]
    if not st: return 0,[]
    pat=re.compile(r'(?<![\u0621-\u064A])(?:[\u0648\u0641\u0628\u0644\u0643])?(?:\u0627\u0644)?'+re.escape(st)+r'(?:\u0627\u062A|\u0629|\u064A\u0646|\u0647\u0627|\u0647\u0645|\u0647)?(?![\u0621-\u064A])')
    hits=[];tot=0
    for k,v in blocks.items():
        c=len(pat.findall(nz(v)))
        if c: hits.append(k); tot+=c
    return tot,hits
WRONG={"طلمبة الزيت":["طرمبة زيت","طرمبة الزيت"],"طلمبة المية":["طرمبة المية"],"شداد كاتينة":["شداد السلسلة","شدّاد السلسلة"],"صمام كهربائي":["الصمام الكهربي","صمام كهربي","الكهربي"],"الشنبر":["الشمبر"],"الردياتير":["الرادياتير"],"الكمبروسر":["الكومبريسور"],"مانفول":["مانيفولد","مانيفول","مانفل"],"كويل":["بوبينة"]}
def wronghits(term):
    vs=WRONG.get(term,[]); out=[]
    for w in vs:
        wp=re.compile(r'(?<![\u0621-\u064A])(?:[\u0648\u0641\u0628\u0644\u0643])?(?:\u0627\u0644)?'+re.escape(nz(w))+r'(?:\u0627\u062A|\u0629|\u064A\u0646)?(?![\u0621-\u064A])')
        for k,v in blocks.items():
            if wp.search(nz(v)): out.append(k)
    return sorted(set(out))
if __name__=='__main__':
    d=json.load(open(local('dict.json')))
    rows=list(csv.reader(open(local('tashkeel.csv'),encoding='utf-8-sig')))[1:]
    have={nz(r[0].split('/')[0].strip()):r for r in rows}
    print("dict terms",len(d),"| tashkeel rows",len(rows))
    hit=0; used=0
    for t in d:
        u,_=usage(t['term'].split('/')[0].strip())
        if u: used+=1
        if nz(t['term'].split('/')[0].strip()) in have: hit+=1
    print("dict terms used in our scripts:",used,"| dict terms already in tashkeel:",hit)
    top=sorted(d,key=lambda t:usage(t['term'].split('/')[0].strip())[0],reverse=True)[:25]
    for t in top:
        u,h=usage(t['term'].split('/')[0].strip())
        print(f"  {u:3d} {t['term'][:30]:32s} heard={t['heard']:>5s} {t['status'][:18]}")
