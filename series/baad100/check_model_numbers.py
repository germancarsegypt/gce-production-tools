# -*- coding: utf-8 -*-
"""يقرا سطور حلقة ويطلع كل رقم منطوق فيها بالعربي، ويتحذّر من «مية» في كود ٢٠٠."""
import sys, re
ONES={"واحد":1,"اتنين":2,"وتنين":2,"تلاتة":3,"أربعة":4,"اربعة":4,"خمسة":5,"ستة":6,"سبعة":7,
      "تمانية":8,"تمن":8,"تسعة":9,"عشرة":10,"حداشر":11,"اتناشر":12,"تلاتاشر":13,"عشرين":20,
      "تلاتين":30,"أربعين":40,"اربعين":40,"خمسين":50,"ستين":60,"سبعين":70,"تمنين":80,"تسعين":90}
def parse(phrase):
    """'مية وستة وسبعين' -> 176 ; 'ميتين واتناشر' -> 212"""
    t=phrase.split()
    base=0
    if t and t[0]=="مية": base=100
    elif t and t[0]=="ميتين": base=200
    else: return None
    val=base
    for w in t[1:]:
        w=w[1:] if w.startswith("و") else w
        if w in ONES:
            v=ONES[w]
            val = val+v if v<20 else val+v
    return val
def main(p):
    for i,l in enumerate(open(p,encoding="utf-8").read().splitlines(),1):
        for m in re.finditer(r"(مية|ميتين)(\s+و?[\u0600-\u06FF]+)*", l):
            v=parse(m.group(0).strip())
            if v: print("سطر %d: «%s» = %d   (%s)"%(i,m.group(0).strip(),v,l.strip()))
if __name__=="__main__": main(sys.argv[1])
