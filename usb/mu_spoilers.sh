#!/bin/sh
# mu_spoilers.sh: the heavy titles, hands-free, one FPS line each (Dan 12/07: "full fps and spoiler tests"). Root.
# Needs Tower's share at /mnt/ai-data (Dreamcast, DOS DOOM, C64, Crysis, GTA III load from it). Same scenes every run:
#   dc       THPS2 intro movie, first 1800 frames (FSR 1)          doomdos  DOS DOOM's own demo loop, 90 s (FSR 1)
#   c64      Frantic Freddy title/attract, 60 s (FSR 1)             crysis   first level from the start, cutscene skipped
#   gta3     intro movies + title, 150 s                                     by Space every 30 s, 240 s (FSR 1)
# The menu is shut for the whole run (one screen writer, DEMSDARULZ) and started again at the end.
# Results: PLAY| lines (fps, 1% low, GPU ms, CPU) per title on stdout; logs in /tmp/sp_<title>.log. Env: ONLY="dc crysis"
M=$(cd "$(dirname "$0")" && pwd); cd "$M" || exit 1
grep -q " /mnt/ai-data " /proc/mounts || { echo "?SHARE NOT MOUNTED: /mnt/ai-data (Dreamcast, DOS, C64, Crysis, GTA III need it)"; exit 1; }
kill "$(cat /tmp/mu_dek.pid 2>/dev/null)" 2>/dev/null; sleep 1; for p in $(pidof fsrvk); do kill "$p" 2>/dev/null; done; sleep 2
back() { [ -n "$(pidof fsrvk)" ] || (DEK_BOOT=0 nohup sh "$M/mu_dek.sh" > /tmp/mu_dek.out 2>&1 < /dev/null &); }
trap back EXIT; export DEK_HOLD=1
res() { echo "== $1 $(grep -aE '^(PLAY\||\?)' /tmp/sp_$1.log | tail -2 | cut -c1-320 | tr '\n' ' ')"; }
k() { docker exec mu_cdr sh -c "echo $1 $2 > /x/keys" 2>/dev/null; }
# Space every 30 s skips the cutscene; from 160 s on it plays: W held, strafe A/D every 5 s, Space jumps (Dan 12/07: "get
# some movement this time, not just standing in npc mode")
space() { (for t in 1 2 3 4 5; do sleep 30; k 32 1; sleep .6; k 32 0; done; sleep 10; k 87 1
	for i in $(seq 1 14); do k 65 1; sleep 2.5; k 65 0; k 68 1; sleep 2.5; k 68 0; k 32 1; sleep .3; k 32 0; done; k 87 0) & }
for t in ${ONLY:-dc doomdos c64 crysis gta3}; do
	case $t in
	dc)      FRAMES=1800 timeout 200 sh mu_play.sh dc fsr1 120 > /tmp/sp_dc.log 2>&1 ;;
	doomdos) timeout 130 sh mu_play.sh doomdos fsr1 90 > /tmp/sp_doomdos.log 2>&1 ;;
	c64)     timeout 100 sh mu_play.sh c64 fsr1 60 > /tmp/sp_c64.log 2>&1 ;;
	crysis)  space; timeout 330 sh ext/crysis/run.sh fsr1 240 > /tmp/sp_crysis.log 2>&1; grep -a "loading time" /tmp/mu_cdr_game.log 2>/dev/null | tail -1 >> /tmp/sp_crysis.log ;;
	gta3)    timeout 220 sh ext/gta3/run.sh fsr1 150 > /tmp/sp_gta3.log 2>&1 ;;
	*)       echo "?unknown $t"; continue ;;
	esac
	res $t; sleep 4
done
echo SPOILERS_DONE
