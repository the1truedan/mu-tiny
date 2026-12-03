#!/bin/sh
# matrix.sh TAG "LABEL MODE KEY=VAL ..." ... : Crysis tweak matrix with the QUICK player (Dan 12/02: "give him non-retardation").
# Player: keys go straight into the box's key pipe from the host (no docker exec per key, which cost 100-200 ms each on the
# Acer's 2-core chip); every mouse gesture is ONE xdotool chain at 60 Hz steps, so turns are smooth, not stop-start.
# He waits for the level to load (Game.log), skips the intro, takes every weapon, then sprints forward the whole run
# (god mode, unlimited suit energy and ammo from game.conf), sweeping the view and firing bursts at whatever is ahead.
cd /media/mudata/mu; export DEK_HOLD=1;   # menu stays down for the whole batch, back once at the end (Dan 12/02)
 TAG=$1; shift; L=/tmp/matrix_$TAG.log; : > $L; R=/run/mu_cdr; KP=$R/x/keys
k() { [ -p $KP ] && echo "$1 $2" > $KP; }
tap() { k $1 1; sleep ${2:-.12}; k $1 0; }
x() { docker exec -e DISPLAY=:7 mu_cdr xdotool "$@" 2>/dev/null; }
sweep() { c=""; i=0; while [ $i -lt $1 ]; do c="$c mousemove_relative -- $2 $3 sleep 0.016"; i=$((i + 1)); done; x $c; }   # one smooth chain
con() { docker exec -e DISPLAY=:7 mu_cdr sh -c "xdotool key grave sleep .3 type --delay 15 \"$1\"; xdotool key Return sleep .2 key grave" 2>/dev/null; }
player() {
  i=0; until grep -q "loading time" $R/game/Game.log 2>/dev/null; do sleep 2; i=$((i + 1)); [ $i -gt 120 ] && return; done
  i=0; while [ $i -lt 12 ]; do tap 32; sleep 2.5; i=$((i + 1)); done              # skip the HALO intro fast
  con "i_giveallitems"; sleep .5; k 87 1; k 304 1                                 # W + sprint held for the whole run
  n=0; while [ -p $KP ]; do n=$((n + 1))
    sweep 20 9 0; x mousedown 1 sleep .35 mouseup 1                                 # turn right, burst
    sweep 14 0 -3; sweep 14 0 3                                                     # glance up and back
    sweep 30 -7 0; x mousedown 1 sleep .5 mouseup 1                                 # swing left, longer burst
    [ $((n % 3)) = 0 ] && { tap 32; x click 5; }                                    # hop + next weapon
    [ $((n % 4)) = 0 ] && { k 65 1; x mousedown 1 sleep .6 mouseup 1; k 65 0; }     # strafe-fire
    sweep 8 2 0
  done
}
mkdir -p /tmp/mxclips
grab() { sleep $1; d=/tmp/mxc_$2; mkdir -p $d; n=0; while [ $n -lt 360 ] && [ -p $KP ]; do cp $R/x/Xvfb_screen0 $d/f$(printf %03d $n).xwd 2>/dev/null; n=$((n + 1)); sleep .07; done   # 30 s clip (Dan 12/02)
  tar cf - -C /tmp mxc_$2 | gzip -1 > /tmp/mxclips/$2.tgz.part && mv /tmp/mxclips/$2.tgz.part /tmp/mxclips/$2.tgz; rm -rf $d; echo "CLIP $2 $n frames" >> /tmp/mxgrabs.log; }
for r in "$@"; do
  set -- $r; lab=$1; m=$2; shift 2
  player & P=$!; grab 165 $lab & G=$!
  env "$@" timeout 360 sh ext/crysis/run.sh $m 240 > /tmp/mx_${TAG}_$lab.txt 2>&1
  kill $P 2>/dev/null; wait $G 2>/dev/null
  { echo "== $lab $m $*"; grep -aE "^(PLAY|DRAWN|ANTIGHOST|ZOMBIE|\?)" /tmp/mx_${TAG}_$lab.txt | cut -c1-900; grep "CLIP $lab " /tmp/mxgrabs.log; grep -a "loading time" /tmp/mu_cdr_game.log | cut -c1-80; } >> $L
  sleep 4
done; echo MATRIXDONE >> $L; [ -f menu_at_boot ] && ! pidof fsrvk >/dev/null && DEK_BOOT=0 nohup sh mu_dek.sh >/dev/null 2>&1 </dev/null &
