# -*- coding: utf-8 -*-
"""قياس Chatterbox المصري على المكنة اللي هو شغال عليها — سطر/دقيقة.

    python3 bench_tts.py            # 14 سطر من نص حلقات حقيقية
"""
import sys, subprocess, time, urllib.request, os, socket, argparse

PKGS = ["resampy==0.4.3", "librosa==0.10.0", "s3tokenizer", "transformers==4.46.3",
        "diffusers==0.29.0", "omegaconf==2.3.0", "resemble-perth==1.0.1",
        "silero-vad==5.1.2", "conformer==0.3.2", "safetensors"]
SPACE = "https://huggingface.co/spaces/oddadmix/Chatterbox-Egyptian"
REPO = "oddadmix/chatterbox-egyptian-v0"
REF = "https://storage.googleapis.com/chatterbox-demo-samples/mtl_prompts/ar_f/ar_prompts2.flac"
LINES = [
    "وساعات القراية تفضل معقولة وهو باظ، فالكنترول بيشتغل على رقم مش حقيقي.",
    "ولو الفرق كبير، يبقى الحساس أو الفيشة، والقطعة بسيطة وبتتوفر بسهولة.",
    "لما السستة تضعف أو الكاوتش يتشقق، الضغط يهرب والمية تغلي بدري.",
    "علامة بسيطة: القربة مليانة والردياتير فاضي والعربية سخنة.",
    "الغطا بيتقاس بالضغط المكتوب عليه، ولو مش مطابق بيتغير، والتكلفة بسيطة.",
    "نقطة مية تحت العربية من ناحية الموتور ومش عارف مصدرها؟ بص على طلمبة المية.",
    "الفتحة دي مقصودة، بتطلع المية بره بدل ما تخش على البلي.",
    "وبص كمان على البلي: لف البكرة بإيدك، مفيش لعب ولا صوت.",
    "التكييف سخن والسخان مفيش؟ السخان مش بيعمل حرارة، هو بياخد حرارة من الموتور.",
    "وترموستات معلق مفتوح بيخلي الموتور بارد، فالسخان يطلع هوا ساقع.",
    "حساس حرارة المية بيكدب",
    "غطا الردياتير الضعيف",
    "طرمبة المية بترشح",
    "السخان بيسخن مرة ومرة لأ",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", type=int, default=14)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    global LINES
    LINES = LINES[:max(1, a.lines)]
    try:
        host = socket.gethostname()
    except Exception:
        host = "?"
    ncpu = os.cpu_count()
    mem = ""
    try:
        for ln in open("/proc/meminfo"):
            if ln.startswith("MemTotal"):
                mem = ln.strip()
    except Exception:
        pass
    print("TAG", a.tag, "HOST", host, "NCPU", ncpu, mem, flush=True)
    t_pip = time.time()
    subprocess.run([sys.executable, "-m", "pip", "install", "-q"] + PKGS, capture_output=True)
    print("pip_s", round(time.time() - t_pip, 1), flush=True)
    if not os.path.isdir("/tmp/sp"):
        subprocess.run(["git", "clone", "--depth", "1", SPACE, "/tmp/sp"], capture_output=True)
    sys.path.insert(0, "/tmp/sp")
    import torch
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    print("device", dev, "gpus", torch.cuda.device_count(),
          torch.cuda.get_device_name(0) if dev == "cuda" else "", flush=True)
    from huggingface_hub import snapshot_download
    t_dl = time.time()
    ck = snapshot_download(REPO, allow_patterns=["ve.pt", "t3_mtl23ls_v2.safetensors", "s3gen.pt",
                                                 "grapheme_mtl_merged_expanded_v1.json",
                                                 "conds.pt", "Cangjie5_TC.json"])
    print("model_dl_s", round(time.time() - t_dl, 1), flush=True)
    from src.chatterbox.mtl_tts import ChatterboxMultilingualTTS
    t_load = time.time()
    m = ChatterboxMultilingualTTS.from_checkpoint(ck + "/", dev)
    print("model_load_s", round(time.time() - t_load, 1), flush=True)
    urllib.request.urlretrieve(REF, "/tmp/ref.flac")
    t0 = time.time()
    for i, txt in enumerate(LINES):
        m.generate(txt, language_id="ar", exaggeration=0.5, temperature=0.8,
                   cfg_weight=0.5, audio_prompt_path="/tmp/ref.flac")
        print("LINE", i + 1, round(time.time() - t0, 1), flush=True)
    d = time.time() - t0
    print("RESULT tag=%s host=%s device=%s n=%d total_s=%.1f sec_per_line=%.1f lines_per_min=%.2f lines_per_hour=%.0f"
          % (a.tag, host, dev, len(LINES), d, d / len(LINES), len(LINES) / d * 60,
             len(LINES) / d * 3600), flush=True)


if __name__ == "__main__":
    main()
