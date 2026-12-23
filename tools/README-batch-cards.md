# batch_cards.py — a batch of cards, with the gate in front

Renders many cards from one manifest. The spell gate runs on **every line of the whole batch first**,
so a typo on card 87 does not cost you the nine minutes before it.

## Manifest

One card per line, tab separated. First column is the image, the rest are the text lines.

```
a167_1.jpg	فلتر الزيت المسدود	بيخنق الموتور
a169_1.jpg	المساعد بيخر زيت	غيّره في أسرع وقت
```

```
python3 batch_cards.py --manifest cards.tsv --image-root /workspace/imgzips --out-dir /tmp/cards
```

Output is `<image-name>.mp4` in `--out-dir`. Exit 3 if the gate blocks anything, 1 if a card fails
to render, 0 otherwise.

## Measured

**The gate is the win, not the parallelism.**

- A batch of 20 cards with a typo on the last one: **stopped in 1.8 s, zero cards written**. Rendering
  serially first would have spent 116 s before reaching that card.
- 6 cards rendered end to end in 37.4 s, 6.2 s per card at `--preset veryfast`.

**Parallelism does nothing on this box.** It has **one core**. Measured: 4 workers gave 6.9 s per
card against 6.1 s for a single worker - pure overhead. The `--workers` flag is there for a machine
that actually has cores.

**`--preset veryfast` is 17% faster** than the medium default: 9.83 s against 8.18 s for the same
card, at **SSIM 0.996** against the medium output. It is the default here.

## Why it does not run the publish gate itself
`image_card.py` already runs the freeze check on its own output. Run `video_qc.py` once over the
output folder instead of once per card - same coverage, one pass.
