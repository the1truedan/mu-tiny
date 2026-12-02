#!/bin/sh
# mu_unmute.sh: called before a game starts. The mixer boots off and at 0%; raise only what is off or at 0, leave any level you set alone.
[ -n "$MUTE" ] && exit 0
command -v amixer >/dev/null || exit 0
sh "$(dirname "$0")/mu_audio.sh" 2>/dev/null   # pick the card with a live output first (Dan 12/02)
up() { o=$(amixer sget "$1" 2>/dev/null | grep '%\]') || return 0; case $o in *"[off]"*) ;; *) echo "$o" | grep -qE '\[[1-9][0-9]*%\]' && return 0 ;; esac
	if echo "$o" | grep -qE '\[[1-9][0-9]*%\]'; then amixer -q sset "$1" unmute; else amixer -q sset "$1" "$2" unmute; fi 2>/dev/null; }
up Master 85%; up Speaker 100%; up Headphone 100%; up PCM 100%
exit 0
