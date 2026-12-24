# Voice-over voice testing (German Cars Egypt)

Approved test line (21 words), no tashkeel:
> الفرامل كانت جوه عند المحور، مش عند العجلة. وده اللي خلاها تقدر تشيل فرامل أكبر من أي عربية تانية في وقتها.

## Reference: Yassin (@yassinkk on TikTok), measured from 2 real videos
- 182 wpm (clip 1, 76 words/25 s) and 161 wpm (clip 2, 67 words/25 s) -> target ~170 wpm
- pauses 0.2-0.6 s, median 0.28 s; speech occupies ~88% of the time
- F0 median 157-175 Hz (young, bright male). **This is the hard constraint: most TTS male voices are 105-130 Hz.**

## Measurements so far (median F0, male band 70-200 Hz)
| engine / voice | F0 Hz | notes |
|---|---|---|
| Edge, all 15 male Arabic voices | 102.6 - 122.6 | best = ar-LB-RamiNeural 122.6; ar-EG-ShakirNeural 110.3 |
| tryhakim `yusuf-egyptian` | 116.1 | Egyptian, natural pace 160 wpm |
| Lahgtna / Chatterbox (HF space) | 238 (female) | dropped, female voice |
| Gemini Orus | 149.5 | Egyptian dialect NOT confirmed |
| Gemini Fenrir | 148.1 | Egyptian confirmed, 186 wpm |
| Gemini Puck | 139.7 | Egyptian confirmed, 168 wpm |
| Gemini Zubenelgenubi | 139.1 | dialect not confirmed |
| Gemini Sadachbia | 132.2 | Egyptian confirmed, 186 wpm |
| **Gemini Achird** | **160.0** | **Egyptian confirmed, 188 wpm; slowed 0.90 -> 169 wpm, 7.46 s** |
| Gemini Iapetus | 144.1 | Egyptian confirmed, 172 wpm (pace already right) |
| Gemini Rasalgethi | 137.9 | Egyptian confirmed, 189 wpm |
| Gemini Umbriel | 133.3 | dialect described only as "Arabic" -> dropped |

## Access notes
- `tools speak` (Gemini TTS) is main-agent only; task agents cannot run it.
- Vault secrets are not readable from a task agent unless the entry has sandbox_access.
  `tools vault write-file --name "<entry>" --key password` copies one into the sandbox
  (used for the Hugging Face token; file lands at /home/sandbox/.vault/<slug>/password).
- Edge TTS fails on any text with tashkeel: strip diacritics before generating.
- TikTok blocks this box's IP (captcha) and yt-dlp has no working impersonation here.
  Working route: cloud browser (user's cookies) -> execute-js to read
  performance.getEntriesByType('resource') for the /video/tos/ mp4 URL -> fetch it in-page,
  decodeAudioData at 16 kHz, return base64 WAV. CDN URLs are IP-bound, so downloading
  them from the box fails.
- tryhakim public demo: POST https://tryhakim.ai/api/public/tts-demo {"text","voice":"yusuf-egyptian"}
  returns mp3 24 kHz; rate limit 5/day. Paid plans: Free 10k credits/mo 10 rpm,
  Starter $4.50 100k 60 rpm, Creator $19 500k 180 rpm.
- FFmpeg concat with `-c copy` on mp3 chunks silently drops audio; concat WAVs with the
  concat filter instead.

## Measuring
`python3 f0.py FILE [WORDS]` -> dur, wpm, median F0, pause list, pause floor.

## Gemini TTS pricing (fetched live from Google's pricing pages, 24 Dec 2026)
Billing is per token; audio = **25 tokens per second** (Google's own note).
| model | input /1M text tokens | output /1M audio tokens | cost for the 420k-char bank |
|---|---|---|---|
| Gemini 3.8 Flash TTS (preview, to 31 Dec 2026) | $0.50 | $9.00 | ~$5.98 |
| Gemini 2.5 Flash TTS | $0.50 | $10.00 | ~$6.64 |
| Gemini 2.5 Pro TTS | $1.00 | $20.00 | ~$13.27 |
| Gemini 3.8 Flash TTS from 1 Jan 2027 | $1.00 | $18.00 | ~$11.96 |
Cloud TTS per character: Chirp 3 HD $30/1M, Neural2 $16/1M, Standard $4/1M, instant custom voice $60/1M.
Chirp 3 HD and Neural2 include 1M free chars/month, but their Arabic voices are MSA, not Egyptian.
Gemini TTS has no free tier. Bank estimate: 420k chars / 15.9 chars-per-second = 7.3 h audio = 0.658M audio tokens.
