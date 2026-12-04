#!/usr/bin/env python3
"""mk_perv.py VOICEDIR OUT_DIR: the cam/mic early warning for mu-tiny (Dan 12/04: "when the camera turns on the computer 90s
talks 'PERRRR VERT - mic and cam on ... NOW. or was it always on? hahhah ... oh, the mic is still on'").

Voice lines are espeak-ng's Klatt voice, rendered once in a throwaway alpine box (same as mk_roast.py):
  perv   -s 95  -p 20 "Purrrrrrrr. VURT!"          cam/mic/both -s 125 -p 40 "Cam on. NOW." / "Mic on. NOW." / "Mic and cam on. NOW."
  always -s 140 -p 55 "Or was it always on?"         laugh -s 175 -p 70 "hah hah. hah hahh. hah hah hah. ahh ha. ah. ah. ha. ah. ahhhhh"
  still  -s 100 -p 25 "Oh. The mic is still on."     off   -s 125 -p 40 "Cam and mic off. Prove it."
  notice -s 135 -p 45 "Attention. Safety notice. The camera and microphone on this computer are now on, and shared with this local
         network only. Anyone in this room can be seen and heard. To turn them off, hold C, then hold M, for four point two seconds."
A SID wolf whistle (two square-wave sweeps) goes in front. 8000 Hz, 4-bit, stored as 8-bit unsigned WAV like mu_roast.wav.
Writes OUT_DIR/perv_{cam,mic,both,still,off,notice}.wav. mu_perv.sh plays perv_<what>.wav, then perv_still.wav if a mic is still open.
"""
import os, sys, wave
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mk_roast import SR, load, gap, norm


def whistle():
    def sweep(f0, f1, sec):
        n = int(sec * SR); f = np.geomspace(f0, f1, n)
        return np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * np.linspace(1, 0.6, n)
    return np.concatenate([sweep(700, 2200, 0.22), gap(0.08), sweep(900, 2600, 0.12), sweep(2600, 600, 0.35)])


def save(path, parts, clear=False):
    x = np.concatenate(parts)                       # clear=True (the safety notice): full 8-bit, so every word is understood
    q = np.clip(np.round((x + 1) * 127.5), 0, 255).astype(np.uint8) if clear else np.clip(np.round((x + 1) * 7.5), 0, 15).astype(np.uint8) * 17
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(1); w.setframerate(SR); w.writeframes(q.tobytes())
    return len(x) / SR


def main(vdir, out):
    v = {k: norm(load(f"{vdir}/{k}.wav")) for k in ("perv", "cam", "mic", "both", "always", "laugh", "still", "off", "notice")}
    v["laugh"] *= 0.85 / 0.95
    for what in ("cam", "mic", "both"):
        s = save(f"{out}/perv_{what}.wav", [norm(whistle(), 0.6), gap(0.15), v["perv"], gap(0.5), v[what], gap(0.6),
                                            v["always"], gap(0.3), v["laugh"], gap(0.1)])
        print(f"perv_{what}.wav {s:.2f} s")
    print(f"perv_still.wav {save(f'{out}/perv_still.wav', [gap(0.7), v['still'], gap(0.1)]):.2f} s")
    print(f"perv_notice.wav {save(f'{out}/perv_notice.wav', [v['notice'], gap(0.6)], clear=True):.2f} s")
    print(f"perv_off.wav {save(f'{out}/perv_off.wav', [v['off'], gap(0.1)]):.2f} s")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
