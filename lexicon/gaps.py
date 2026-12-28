# -*- coding: utf-8 -*-
import csv,re
from collections import defaultdict,Counter
from paths import local
rows=list(csv.reader(open(local('terms_master.csv'),encoding='utf-8-sig')))[1:]
def eps(r):
    s=r[7]
    if not re.match(r'\d',s): return []
    part=s.split('—',1)[1] if '—' in s else ''
    return [x.strip().rstrip('…').strip() for x in part.split('،') if x.strip()]
def usg(r):
    m=re.match(r'(\d+)',r[7]); return int(m.group(1)) if m else 0
used=[r for r in rows if re.match(r'\d',r[7]) or 'الشكل الغلط' in r[7]]
print("total rows",len(rows),"| used",len(used))
print(Counter(r[9] for r in rows).most_common())
print("status:",Counter(r[6] for r in rows).most_common())
# ---- section 1: in our scripts, not in merged dictionary ----
s1=[r for r in rows if r[9]=='سكربتاتنا' and (re.match(r'\d',r[7]))]
s1.sort(key=lambda r:(-len(eps(r)),-usg(r)))
print("\nS1 candidates:",len(s1))
# ---- section 2: in dictionary but unconfirmed ----
s2=[r for r in used if r[9].startswith('قاموس') and r[6] in ('محتاج تشكيل','مقترح — محتاج مراجعة')]
s2.sort(key=lambda r:(-len(eps(r)),-usg(r)))
print("S2 candidates:",len(s2))
# ---- section 3: conflicting forms ----
def key(t):
    k=re.sub(r'[\u064B-\u0652\u0670\u0653-\u0655\u0640]','',t)
    k=k.replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ى','ي').replace('ة','ه')
    k=k.strip()
    if k.startswith('ال'): k=k[2:]
    for suf in ('ات','ين','ون'):
        if k.endswith(suf) and len(k)>4: k=k[:-len(suf)]
    return k
g=defaultdict(set); rowof={}
for r in rows:
    first=r[1].split('/')[0].strip()
    k=key(first)
    g[k].add(first); rowof.setdefault(k,[]).append(r)
conf=[(k,v) for k,v in g.items() if len(v)>1]
conf.sort(key=lambda kv:-sum(len(eps(r)) for r in rowof[kv[0]]))
print("S3 groups:",len(conf))
for k,v in conf[:12]:
    print("  ",k,"->",v,"| eps:",[len(eps(r)) for r in rowof[k]])
