#!/usr/bin/env bash
# إعادة توليد سطر واحد بنفس إعدادات vo_shard.py: Edge وإلا الـworker، ونفس التقطيع والصيغة.
# بيتنادى من voice_qc.py عن طريق --regen-cmd، والنص بيوصل في GCE_QC_TEXT.
#   python3 tools/voice_qc.py ... --regen-cmd 'bash tools/vo_regen.sh {out}'
set -euo pipefail
OUT="${1:?محتاج مسار الملف}"
TEXT="${GCE_QC_TEXT:?GCE_QC_TEXT مش موجود}"
TRIM="silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05:stop_periods=-1:stop_threshold=-45dB:stop_silence=0.20"
TMP="$(mktemp /tmp/vo_regen_XXXXXX.mp3)"
python3 orchestrator/voice/tts.py --text "$TEXT" --out "$TMP" >/dev/null
SRC="$TMP"
[ -f "$SRC" ] || SRC="${TMP%.mp3}.wav"
[ -f "$SRC" ] || { echo "مفيش ملف صوت اتولد" >&2; exit 1; }
ffmpeg -v error -y -i "$SRC" -af "$TRIM" -ac 1 -ar 24000 "$OUT"
rm -f "$TMP" "${TMP%.mp3}.wav"
