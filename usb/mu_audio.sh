#!/bin/sh
# mu_audio.sh: point ALSA's default at the sound card that has a live output (Dan 12/02: "sound output on all systems is routed
# proper to available speaker vs unplugged additional audio port"). Runs before every game (mu_unmute.sh), so a plug change is
# picked up at the next launch. Score per card, highest wins, lower card number on a tie:
#   4  a sensed analog jack is plugged (Headphone / Line Out / Headset Jack = on)
#   3  a USB audio card with no jack sensing (plugged in on purpose, e.g. the NUC's MicroII)
#   2  a built-in speaker (Speaker Phantom Jack = on: the laptop's own speakers)
#   1  HDMI/DP with a monitor on it (device = that port's pcm)
#   0  nothing live (a dock or HDMI port with nothing plugged in): never picked
# MU_AUDIO_CARD=N forces card N. MU_AUDIO_DRY=1 prints the pick without writing. Writes /etc/asound.conf when root, else ~/.asoundrc.
command -v amixer >/dev/null || exit 0
best=-1; bc=0; bd=0; why="no card"
for n in $(sed -n 's/^ *\([0-9][0-9]*\) \[.*/\1/p' /proc/asound/cards 2>/dev/null); do
	j=$(amixer -c "$n" contents 2>/dev/null | grep -A2 "Jack'" | grep -E "name=|: values" | paste - - | sed -E "s/.*name='([^']*)'.*values=(on|off).*/\1=\2/")
	usb=0; case "$(sed -n "s/^ *$n \[[^]]*\]: \([^ ]*\).*/\1/p" /proc/asound/cards)" in USB-Audio) usb=1 ;; esac
	s=0; d=0; r=""
	# Phantom jacks read "on" forever (connector exists, nothing sensed): never "plugged" (Inspiron 5555 Headset Mic Phantom Jack, 12/10)
	if echo "$j" | grep -v Phantom | grep -qE "^(Headphone|Line Out|Front Headphone|Headset)[^=]*Jack=on$"; then s=4; r="jack plugged"
	elif [ "$usb" = 1 ] && [ -z "$j" ]; then s=3; r="USB audio, no jack sensing"
	elif echo "$j" | grep -q "^Speaker Phantom Jack=on$"; then s=2; r="built-in speaker"
	elif p=$(echo "$j" | sed -n 's/^HDMI\/DP,pcm=\([0-9]*\) Jack=on$/\1/p' | head -1) && [ -n "$p" ]; then s=1; d=$p; r="HDMI/DP monitor on pcm $p"
	fi
	if [ -n "$MU_AUDIO_CARD" ]; then if [ "$n" = "$MU_AUDIO_CARD" ]; then s=9; r="forced by MU_AUDIO_CARD"; else s=0; fi; fi
	[ "$s" -gt "$best" ] && [ "$s" -gt 0 ] && { best=$s; bc=$n; bd=$d; why=$r; }
done
name=$(sed -n "s/^ *$bc \[\([^] ]*\).*/\1/p" /proc/asound/cards 2>/dev/null)
if [ "$best" -le 0 ]; then echo "AUDIO no live output found (nothing plugged in?); default left as is"; exit 0; fi
echo "AUDIO card $bc ($name) device $bd: $why"
[ -n "$MU_AUDIO_DRY" ] && exit 0
conf="defaults.pcm.card $bc
defaults.pcm.device $bd
defaults.ctl.card $bc"
if [ "$(id -u)" = 0 ]; then f=/etc/asound.conf; else f=$HOME/.asoundrc; fi
[ "$(cat "$f" 2>/dev/null)" = "$conf" ] || printf '%s\n' "$conf" > "$f"
exit 0
