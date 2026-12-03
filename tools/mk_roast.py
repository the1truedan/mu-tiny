#!/usr/bin/env python3
"""mk_roast.py VOICEDIR OUT_DIR: build the boot roast sound for mu-tiny (Dan 12/02, "my christmas gift to myself").

A record scratch with a SID-style glitch, then an 80s synth voice: "BOOM ... ROASTED ... ahh ah-hah-hah ...".
The voice lines are espeak-ng's Klatt voice (a formant synth like the DECtalk-era machines), rendered once in a
throwaway alpine box:  espeak-ng -v en-us+klatt -s 120 -p 35 -w boom.wav "BOOM."   (roasted: -s 110 -p 30;
laugh: -s 175 -p 70 "Ahh. ah hah hah. hah hah hah. ha ha ha. ha. ah. hah. ha. ahhhhhh")
Everything is cut to 8000 Hz, 4-bit: 16 levels, the way C64 sample players pushed digis through the SID volume
register. Stored as 8-bit unsigned WAV (aplay plays it anywhere), but only 16 values ever occur (0, 17, ... 255).
Writes OUT_DIR/mu_roast.wav and OUT_DIR/mu_roast.cue ("boom 1.02" style lines for the screen flashes).
"""
import sys, wave
import numpy as np

SR = 8000
rng = np.random.default_rng(1982)


def load(p):
    with wave.open(p) as w:
        sr, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
        x = np.frombuffer(w.readframes(n), "<i2").astype(np.float32) / 32768
    if ch > 1:
        x = x.reshape(-1, ch).mean(1)
    idx = (np.arange(int(len(x) * SR / sr)) * sr / SR).astype(int)   # plain decimation: the aliasing is the point
    x = x[idx]
    nz = np.nonzero(np.abs(x) > 0.02)[0]                              # trim espeak's silence
    return x[nz[0]:nz[-1] + 1] if len(nz) else x


def scratch(sec=0.85):
    # The "record": a C64-ish pulse chord with a noise snare, 2 s long, then played with a hand on it.
    t = np.arange(2 * SR) / SR
    rec = sum(np.sign(np.sin(2 * np.pi * f * t) + 0.3) for f in (110, 138.6, 164.8)) / 3
    rec = 0.6 * rec + 0.4 * rng.uniform(-1, 1, len(t)) * (np.sin(2 * np.pi * 4 * t) > 0.6)
    n = int(sec * SR); tt = np.arange(n) / SR
    v = 2.2 * np.sin(2 * np.pi * 3.2 * tt) * (1 + 0.5 * np.sin(2 * np.pi * 7 * tt))   # forward-back strokes ("wicka")
    pos = np.clip(0.6 * SR + np.cumsum(v), 0, len(rec) - 2)
    i = pos.astype(int); f = pos - i
    out = rec[i] * (1 - f) + rec[i + 1] * f
    out *= np.minimum(1, np.abs(v) / 0.6)                            # silent at each turn-around, like a real scratch
    g0 = int(0.55 * SR)                                              # SID glitch tail: arpeggio stepping every 20 ms
    step = int(0.02 * SR); seg = []
    for k in range((n - g0) // step + 1):
        fr = rng.choice([220, 277, 330, 440, 554, 660, 880, 1318])
        ts = np.arange(step) / SR
        seg.append(np.sign(np.sin(2 * np.pi * fr * ts)) * (0.8 if k % 3 else 0.3))
    gl = np.concatenate(seg)[:n - g0]
    out[g0:] = 0.5 * out[g0:] + 0.6 * gl * np.linspace(1, 0.2, n - g0)
    return out


def gap(s):
    return np.zeros(int(s * SR), np.float32)


def norm(x, peak=0.95):
    return x * (peak / max(1e-6, np.abs(x).max()))


def main(vdir, out):
    parts, cue, t = [], [], 0.0
    def add(name, x):
        nonlocal t
        if name:
            cue.append(f"{name} {t:.3f}")
        parts.append(x); t += len(x) / SR
    add("scratch", norm(scratch()))
    add(None, gap(0.12))
    add("boom", norm(load(f"{vdir}/boom.wav")))
    add(None, gap(0.45))                                             # "BOOM ...."
    add("roasted", norm(load(f"{vdir}/roasted.wav")))
    add(None, gap(0.35))                                             # "ROASTED ..."
    add("laugh", norm(load(f"{vdir}/laugh.wav"), 0.85))
    add("end", gap(0.1))
    x = np.concatenate(parts)
    q = np.clip(np.round((x + 1) * 7.5), 0, 15).astype(np.uint8) * 17   # 4-bit: 16 levels, stored as 8-bit unsigned
    with wave.open(f"{out}/mu_roast.wav", "wb") as w:
        w.setnchannels(1); w.setsampwidth(1); w.setframerate(SR); w.writeframes(q.tobytes())
    open(f"{out}/mu_roast.cue", "w").write("\n".join(cue) + "\n")
    print(f"{len(x) / SR:.2f} s, {len(np.unique(q))} levels, {len(q)} bytes;", " | ".join(cue))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
