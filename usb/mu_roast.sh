#!/bin/sh
# mu_roast.sh: boot roast (Dan 12/02, "my christmas gift to myself"). Speakers up to 99%, a 4-bit record scratch with a
# SID glitch, BOOM / ROASTED flashing on the panel while an 80s synth voice says it and laughs, then the volume goes
# back to 80% and boot carries on to the cube and the C64 menu. Sound: mu_roast.wav (8 kHz, 16 levels; built by
# tools/mk_roast.py). Turn it off: touch no_roast in this folder. Root (boot hook).
# Ears first: 99% only on speakers. With headphones or a headset in the jack it plays at 40% and leaves your level.
M=$(cd "$(dirname "$0")" && pwd)
[ -f "$M/no_roast" ] && exit 0
[ -f "$M/mu_roast.wav" ] && command -v aplay >/dev/null || exit 0
sh "$M/mu_audio.sh" 2>/dev/null                       # the card with a live output (speakers unless a jack is in use)
# Phantom jacks only say the connector exists and read "on" forever (Inspiron 5555: "Headset Mic Phantom Jack"), so they
# never count as plugged in; that made the 12/10 Inspiron roast play at 40%.
jack=$(amixer contents 2>/dev/null | grep -A2 "Jack'" | grep -E "name=|: values" | paste - - | grep -E "name='(Headphone|Headset|Front Headphone)[^']*Jack'" | grep -v Phantom | grep -c "values=on")
if [ "${jack:-0}" -gt 0 ]; then
	amixer -q sset Master 40% unmute 2>/dev/null; after=40%
else
	for c in Speaker PCM; do amixer -q sset "$c" 100% unmute 2>/dev/null; done
	amixer -q sset Master 99% unmute 2>/dev/null; after=80%
fi
printf '\033[?25l' > /dev/tty1 2>/dev/null             # no text cursor over the flash
python3 "$M/mu_roast.py" 2>/dev/null || aplay -q "$M/mu_roast.wav" 2>/dev/null
amixer -q sset Master $after 2>/dev/null
exit 0
