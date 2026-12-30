import json,subprocess,sys,os,re,urllib.parse
sys.path.insert(0,"gates")
from check_photos import people_hits
from PIL import Image
UA="Mozilla/5.0 (compatible; GCE-photo-check/1.0)"
os.makedirs("/tmp/px",exist_ok=True)
def page(q):
    url="https://pixabay.com/images/search/%s/"%urllib.parse.quote(q)
    out=subprocess.run(["curl","-sL","-A",UA,url],capture_output=True,text=True).stdout
    return sorted(set(re.findall(r"https://cdn\.pixabay\.com/photo/[^ \")\']+\.jpg", out)))
for q in sys.argv[1:]:
    urls=page(q)[:16]
    print("###",q,len(urls))
    keep=[]
    for u in urls:
        big=re.sub(r"_\d+\.jpg$","_1280.jpg",u)
        f="/tmp/px/%s_%02d.jpg"%(re.sub(r'\W+','_',q)[:12],len(keep))
        subprocess.run(["curl","-sL","-A",UA,"-o",f,big],capture_output=True)
        try: im=Image.open(f); im.load()
        except Exception: continue
        if min(im.size)<900: continue
        pp=people_hits(f)
        keep.append({"f":f,"u":big,"ppl":pp,"size":im.size})
        print("   ppl=%d %s %s"%(pp,im.size,u.split('/')[-1][:50]))
    json.dump(keep,open("/tmp/px/%s.json"%re.sub(r'\W+','_',q)[:12],"w"))
