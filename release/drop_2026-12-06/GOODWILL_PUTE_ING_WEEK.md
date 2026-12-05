# µ-ω.Ω.ω  W.O.W. — Goodwill'pute'ing Week

*The omega reflects the mu.* **µ** is the tiny start; **ω.Ω.ω** is what it grows into.

For one week, an **HPE ML350 Gen10** tower server, the kind companies retire to a dusty shelf, is **free for anyone** to send compute jobs to. It boots M.U.T.I.N.Y. from its own internal USB port and runs on mining-era Pascal cards that the market prices as e-waste. *The µ is coming from inside the server.* After the week it goes back to work as Dan's Alpine model host.

## What's in the box
| Part | Now |
|---|---|
| Server | HPE ML350 Gen10, latest HPE firmware |
| CPU / RAM | 1 Xeon, 16 GB ECC (CPU 2 adds slots 5–8 later) |
| GPUs | NVIDIA P106-100 6 GB (Pascal mining cards, no display out): 2 cards at start, up to 6 |
| Boot | M.U.T.I.N.Y. on the internal USB port; models on a USB3 stick or SSD |

## What you can send (the week's menu)
- Small LLM prompts (local models that fit in 6 GB per card), with tokens per second shown.
- Speech-to-text of a short clip you own (Whisper-class).
- Music stem separation (Demucs).
- Image and object detection (YOLO).
- Matrix-math benchmarks: see what a "dead" card still does.

Every job shows on the live board: queue, progress, tok/s, GPU temperature, and **watts per job**. We publish the energy, not only the speed: old cards save on manufacturing, not on electricity, and we show both.

## Dates
Opens after burn-in passes (each card: 10-minute load, temperature log, all 6 GB verified). Target: **[week of ___]** (Dan sets it).

## House rules
- Fixed job types only; no arbitrary code. Jobs run in a sealed container with no network and no access to anything else.
- Your files are deleted when your job finishes.
- No illegal content, no other people's personal data, no medical records.
- Free means free: no account, no payment. Fair share per person per day.
- Don't hack it, please. It's a gift.

## Before it opens (Dan's checklist)
- [ ] Burn-in every card (inside the eBay return window).
- [ ] Power-cap each card (`nvidia-smi -pl`); check the room's breaker before more than 3 cards.
- [ ] Airflow: the passive cards need the fan cage over their slots.
- [ ] Intake page behind a Cloudflare Tunnel; the server itself never on the open internet (Tailscale inside).
- [ ] The ML350 holds no evidence, family data or keys during the week.

Merry Christmas, from M.U.T.I.N.Y., via Dan the Man Adams (c/o J.C. + C.C.)
