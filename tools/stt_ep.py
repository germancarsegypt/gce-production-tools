# -*- coding: utf-8 -*-
"""stt_ep — تفريغ سطور حلقة محليًا (faster-whisper small) → vo/transcripts.json.

  python3 tools/stt_ep.py queue_v6/s95 [حد أقصى للسطور]

بيكتب بعد كل سطر، فلو الاتصال أو الوقت قطع، يعيد من حيث وقف.
"""
import json, os, sys, glob
from faster_whisper import WhisperModel
ep = sys.argv[1].rstrip("/")
vo = os.path.join(ep, "vo")
out = os.path.join(vo, "transcripts.json")
tr = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
files = sorted(glob.glob(os.path.join(vo, "*_l[0-9][0-9].wav"))) or \
        sorted(glob.glob(os.path.join(vo, "[0-9][0-9].wav")))
lim = int(sys.argv[2]) if len(sys.argv) > 2 else len(files)
m = WhisperModel("small", device="cpu", compute_type="int8", download_root="/tmp/fw")
for f in files[:lim]:
    import re as _re
    _b = os.path.basename(f)
    _m = _re.search(r"_l(\d+)\.wav$", _b) or _re.match(r"^(\d+)\.wav$", _b)
    n = str(int(_m.group(1)))
    if n in tr:
        continue
    segs, _ = m.transcribe(f, language="ar", beam_size=1)
    tr[n] = " ".join(s.text.strip() for s in segs).strip()
    json.dump(tr, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(n, tr[n][:60], flush=True)
print("خلص:", len(tr))
