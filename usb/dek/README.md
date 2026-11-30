# .DEK_ decks (preview)
A deck is a small JSON file that says what to fetch, its SHA-256, its license and source, and what the machine needs.
`dek` only **lists and checks** decks today. It does not download, mount or run anything.

| Extension | Medium |
|---|---|
| `.DEKFLP_` | floppy |
| `.DEKCAS_` | cassette |
| `.DEKmTAP_` | mini-tape (case is ignored, FAT sticks ignore it too) |
| `.DEKPLT_` | platter |
| `.DEKHDD_` | a whole device, named exactly, read-only unless the owner confirms, for one VM or container |
| `.DEKSET_` | a set of the above, each pinned by SHA-256 |

**Why `.DEK`:** DEK = deck, and it is a winking man lying on his side. The dot is his eye, D his wide smile, E his shoulders, arms and
torso, K his waist and legs. **Why the underscore:** a nod to the DOS installer disks (`SETUP.EX_`), where it meant "expand me". Here it
underscores the next process. Design by the1truedan. Not a Magic Online `.dek` file.

    sh dek.sh                      # puts dek and :DEK in /run/dek (RAM)
    :DEK LIST examples
    :DEK CHECK examples/FIRST.DEKSET_
    python3 test_dek.py

Answers: `OK`, `?LOAD ERROR` (bad deck), `?DISK NOT FOUND` (good deck, wrong machine; give the machine with `--node`).
No roms, no firmware, no one else's IP. Files named PLACEHOLDER show the format only.
