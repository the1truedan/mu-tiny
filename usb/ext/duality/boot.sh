#!/bin/sh
# ext/duality/boot.sh: μ-tiny-dual-ity, the itty bitty dual boot thumbdrive (Dan 12/13).
# Adds an OpenCore + macOS recovery side to a μ-tiny stick, built on the owner's own machine: OpenCore and kexts from
# their GitHub releases, the recovery image from Apple via OpenCorePkg's macrecovery.py. The repo ships no Apple bits
# and no prebuilt EFI. Board templates: boards/*.json (Auron_Paine first). Private use: Apple's license covers Apple hardware.
# At boot (no arguments) it does nothing; run it on demand:
#   boot.sh probe | fetch | efi | write --esp /media/sdb1 --rec /media/mudata [--yes] | bootentry --disk /dev/sdb --part 1 [--yes]
D=$(dirname "$0")
[ $# -eq 0 ] && exit 0
case "$1" in write|bootentry) [ "$(id -u)" = 0 ] || exec doas sh "$0" "$@" ;; esac
exec python3 "$D/duality.py" "$@"
