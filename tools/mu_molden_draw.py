#!/usr/bin/env python3
"""µ Molden Ticket draw: a fair, public, repeatable random pick.

  python3 mu_molden_draw.py entries.txt SEED [N=5]

entries.txt: one entry per line (for example the video link). Blank lines and duplicates are ignored.
SEED: a public value nobody knew before entries closed (e.g. the first Bitcoin block hash after the close time).
Each entry gets score = SHA-256(SEED + "\\n" + entry); the N lowest scores win. Anyone with the same list and seed
gets the same winners. Publish SHA-256 of entries.txt before the draw so the list can't be changed afterwards.
"""
import hashlib, sys

def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    path, seed = sys.argv[1], sys.argv[2].strip()
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    raw = open(path, "rb").read()
    entries = list(dict.fromkeys(l.strip() for l in raw.decode("utf-8").splitlines() if l.strip()))
    print(f"entries file sha256 {hashlib.sha256(raw).hexdigest()}  ({len(entries)} unique entries)")
    print(f"seed {seed}")
    scored = sorted((hashlib.sha256(f"{seed}\n{e}".encode()).hexdigest(), e) for e in entries)
    for i, (h, e) in enumerate(scored[:n], 1):
        print(f"winner {i}: {e}  (score {h[:16]})")

if __name__ == "__main__":
    main()
