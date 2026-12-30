# -*- coding: utf-8 -*-
import csv, os, subprocess, sys
LEAD, GAP, TAIL = 0.4, 0.6, 0.4
PAD = 0.45
def dur(p):
    r = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p],capture_output=True,text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0.0
def main(ep):
    base="/workspace/gce/fline/%s"%ep; vod="/workspace/gce/fline/vo_%s"%ep
    beats=list(csv.DictReader(open(base+"/beats.csv",encoding="utf-8-sig")))
    wavs={}
    for i in range(1,len(beats)+1):
        p=os.path.join(vod,"ep%s_l%02d.wav"%("".join(c for c in ep if c.isdigit()),i))
        if not os.path.exists(p):
            cand=[x for x in sorted(os.listdir(vod)) if x.endswith("_l%02d.wav"%i)]
            p=os.path.join(vod,cand[0]) if cand else p
        wavs[i]=p
    for i,b in enumerate(beats,1):
        vd=dur(wavs[i]); b["dur_s"]=str(round(max(float(b["dur_s"]),vd+PAD),2))
    keys=[k for k in beats[0].keys()]
    with open(base+"/beats.csv","w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=keys); w.writeheader(); w.writerows(beats)
    total=LEAD+sum(float(b["dur_s"]) for b in beats)+GAP*(len(beats)-1)+TAIL
    ins=[]; t=LEAD
    for i,b in enumerate(beats,1):
        ins.append((t+0.10,wavs[i])); t+=float(b["dur_s"])+GAP
    inputs=["-f","lavfi","-t","%.2f"%total,"-i","anullsrc=r=24000:cl=mono"]
    for _,p in ins: inputs+=["-i",p]
    fc=[]; labels=["[0:a]"]
    for k,(st,p) in enumerate(ins,1):
        fc.append("[%d:a]adelay=%d|%d[a%d]"%(k,int(st*1000),int(st*1000),k)); labels.append("[a%d]"%k)
    fc.append("%samix=inputs=%d:normalize=0:duration=longest[out]"%("".join(labels),len(labels)))
    aud="/tmp/%s_vo.wav"%ep
    subprocess.run(["ffmpeg","-v","error","-y"]+inputs+["-filter_complex",";".join(fc),"-map","[out]","-ac","1","-ar","24000",aud],check=True)
    print("audio %.2f ث (متوقع %.2f)"%(dur(aud),total)); print(aud)
if __name__=="__main__": main(sys.argv[1])
