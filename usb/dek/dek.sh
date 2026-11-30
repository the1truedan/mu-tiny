#!/bin/sh
# scripts call "dek"; people type ":DEK". Run once at boot: puts both in /run/dek (RAM; a colon file name cannot live on a FAT stick).
# Never name a command ".DEK": ". DEK" with a stray space would source a file into the shell.
set -eu
src=$(cd "$(dirname "$0")" && pwd); d=${DEK_BIN:-/run/dek}; mkdir -p "$d"
printf '#!/bin/sh\nexec python3 -I "%s/dek.py" "$@"\n' "$src" > "$d/dek"; chmod 755 "$d/dek"; ln -sf dek "$d/:DEK"
echo "PATH=$d:\$PATH"
