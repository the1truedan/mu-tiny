# FOR RELEASE SUNDAY, DECEMBER 6, 2026, 7:00 AM CT

## Can it run Crysis? A $40 Chromebook can now. M.U.T.I.N.Y. v0.2.0 turns the old PCs in your closet into a GPU compute and game network.

**The µ is coming from inside the server.**

Kenosha County, Wisconsin. Today **M.U.T.I.N.Y. (Mothballed Units Turned Into Networked Yield)** releases **v0.2.0**, free and open source (MIT), as a Christmas drop. It's a USB kit and a 150 MB Alpine Linux container that make old x86 PCs into one network of compute nodes: laptops, Chromebooks, office towers and retired enterprise servers.

No NVIDIA proprietary driver. No libcuda. No cloud account. Plug in the stick, boot, and the node joins the network.

### What a mothballed machine can do (measured, not promised)

| Machine | What it ran | Result |
|---|---|---|
| Acer C740 Chromebook (2-core Celeron 3205U, 4 GB) | **Crysis** (2007), island level, 640×480 Low upscaled with AMD FSR 1 | 34–46 fps most of the time |
| Same Chromebook | DOOM, Freedoom, Genesis, NES, Master System, upscaled to 720p | locked 60 fps |
| 2013 Asus laptop (i7-4500U, GT 745M) | Crysis / GTA III | 43–48 fps / 59 fps |
| RTX 4060 Ti on Alpine, **no NVIDIA driver stack** | tinygrad matrix math, YOLO26 object detection | 2,094–2,293 GFLOPS; 39–40 ms per frame |
| Quadro P2000 (2017), no NVIDIA driver | open-source nouveau + Mesa | 99.5 GFLOPS |

We looked and couldn't find anyone else who has posted the original Crysis running on a Celeron Chromebook with FSR. If you have, tell us, and we'll link you.

### New in v0.2.0

- **The DEK menu:** a C64-style game and app launcher. It renders at 320×200 and upscales to 720p with FSR 1, at 69.420 fps by default.
- **P.H.O.N.E.M.E.S.:** every node "phones home" its screen, view only, onto one 9-window wall with live GPU dials.
- **Stick kit:** builds a bootable USB with a data partition and a shared exFAT partition that Windows, Mac and Linux can all read.
- **µ power button:** shutdown as a show (glitch freeze, Solitaire card fill, melt, SID chip sound, blackout).
- **Low-vision friendly:** big Atkinson Hyperlegible type, and nothing on screen flashes fast enough to risk a seizure.
- **Privacy by default:** the camera and microphone are off at boot. Hold C and tap M to turn them on.

### 🎟️ The µ Molden Ticket: 5 free tickets for the holidays

Not golden. Molden. Record a short video, say **"mu-tiny please,"** and tell us what you want to run. mu-tiny draws **5 winners** at random, in public, with a draw anyone can re-run. Each winner gets **5 hours** on the Crysis-running Chromebook to run a game or disc image they own, and can stream it to their own channel. It's for anyone without a gaming PC this Christmas. Rules: `MOLDEN_TICKET.md`.

### Coming next: rent the tiniest compute on the internet, live

The Acer Chromebook goes on the air. Send it a small compute job, and a 24/7 livestream shows the queue as it runs: each job's progress, tokens per second, CPU and GPU load, temperature and watts. It's a public scoreboard for the cutest data center in the world, with a chat assistant to take your job. Small test jobs first; details to follow.

- **µ-mngr:** *the tiny USB that schools your foolish agents. One nudge at a time, as fast and often as the framework allows.* An AI orchestrator on a stick.
- **µ-ω.Ω.ω — W.O.W. Goodwill'pute'ing Week:** an HPE ML350 Gen10 tower server, pulled off the dusty shelf and running on mining-era Pascal cards, is **free for anyone for one week**. Send it an LLM prompt, a speech-to-text clip, a song to split into stems, or a benchmark, and watch it run live with tokens per second and watts per job. *The omega reflects the mu. All your enterprise server bases belong to µs.* Dates follow the card burn-in.

### Why

"Somewhere in your house there's a laptop that works fine, and a company told you it's too old. It isn't. Put a µ on it." Dan the Man Adams, creator of M.U.T.I.N.Y.

### Get it

- Code, kit and release: **github.com/the1truedan/mu-tiny** (v0.2.0)
- License: MIT. Third-party licenses and trademarks: `NOTICES.md`. Games are not included: bring your own copies.

Merry Christmas, from M.U.T.I.N.Y., via Dan the Man Adams (c/o J.C. + C.C.)

**Press and creators:** [contact line — Dan to fill in]

###

*Crysis, GTA III, DOOM, NVIDIA, AMD FSR, HPE and Chromebook are trademarks of their owners. M.U.T.I.N.Y. is not affiliated with or endorsed by them.*
