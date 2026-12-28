# -*- coding: utf-8 -*-
import csv,re,difflib
from collections import defaultdict
from paths import local
rows=list(csv.reader(open(local('terms_master.csv'),encoding='utf-8-sig')))[1:]
def eps(r):
    s=r[7]
    if not re.match(r'\d',s): return []
    part=s.split('—',1)[1] if '—' in s else ''
    return [x.strip().rstrip('…').strip() for x in part.split('،') if x.strip()]
def usg(r):
    m=re.match(r'(\d+)',r[7]); return int(m.group(1)) if m else 0
def nz(x): return re.sub(r'[\u064B-\u0652\u0670\u0653-\u0655\u0640]','',x).replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ى','ي').replace('ة','ه')
def skel(t):
    k=nz(t).strip()
    if k.startswith('ال'): k=k[2:]
    for suf in ('ات','ين','ون'):
        if k.endswith(suf) and len(k)>4: k=k[:-len(suf)]
    return k.replace(' ','')
# clusters of similar skeletons
items=[(r,skel(r[1].split('/')[0].strip())) for r in rows]
clusters=[]
for r,k in items:
    placed=False
    for c in clusters:
        if difflib.SequenceMatcher(None,c['k'],k).ratio()>=0.82:
            c['members'].append(r); placed=True; break
    if not placed: clusters.append({'k':k,'members':[r]})
conf=[c for c in clusters if len({skel(m[1].split('/')[0].strip()) for m in c['members']})>1]
conf.sort(key=lambda c:-sum(len(eps(m)) for m in c['members']))
print("real conflict clusters:",len(conf))
for c in conf:
    print("  ",[ (m[1],len(eps(m)),m[6][:14]) for m in c['members']])
