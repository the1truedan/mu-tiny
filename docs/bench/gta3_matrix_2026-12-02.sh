#!/bin/sh
# g3matrix.sh "LABEL MODE KEY=VAL ..." ... : GTA III tweak runs on the Acer with clips (Dan 12/02 "try the next tweak runs with gta3 to get better clips").
# Quick player: keys straight into the box's key pipe, each camera move is one smooth xdotool chain. Enter through the intro and
# into a new game, cheats typed slowly (weapons, health, armour), then run, jack a car, drive and swerve, sweep the camera.
# Clip: 120 grabs of the game screen (~12 s) late in each run, gzipped in /tmp/g3clips. Runs one game at a time; the runner
# pauses the menu and double-taps stale players (pidof fix, 12/02).
cd /media/mudata/mu; export DEK_HOLD=1;   # menu stays down for the whole batch, back once at the end (Dan 12/02)
 L=/tmp/g3matrix.log; : > $L; R=/run/mu_cdr; KP=$R/x/keys; mkdir -p /tmp/g3clips
k() { [ -p $KP ] && echo "$1 $2" > $KP; }
tap() { k $1 1; sleep ${2:-.15}; k $1 0; }
x() { docker exec -e DISPLAY=:7 mu_cdr xdotool "$@" 2>/dev/null; }
sweep() { c=""; i=0; while [ $i -lt $1 ]; do c="$c mousemove_relative -- $2 $3 sleep 0.016"; i=$((i + 1)); done; x $c; }
cheat() { x type --delay 90 "$1"; sleep .6; }
player() {
  i=0; until [ -p $KP ]; do sleep 1; i=$((i + 1)); [ $i -gt 60 ] && return; done
  sleep 10; i=0; while [ $i -lt 14 ]; do tap 13; sleep 2; i=$((i + 1)); done           # intro movies, menu, new game, opening cutscene
  sleep 6; tap 13; sleep 3
  cheat GUNSGUNSGUNS; cheat GESUNDHEIT; cheat TORTOISE
  n=0; while [ -p $KP ]; do n=$((n + 1))
    k 87 1; k 32 1; sweep 25 8 0; sleep 1.5; sweep 25 -8 0; k 32 0                  # sprint ahead, look both ways
    tap 70; sleep 2.5                                                                # F: get into whatever car is near
    k 87 1; sleep 2; k 68 1; sleep .8; k 68 0; sleep 1.5; k 65 1; sleep .8; k 65 0  # drive, swerve right, swerve left
    sleep 2; k 32 1; sleep .5; k 32 0; k 87 0                                        # handbrake
    x mousedown 1 sleep .5 mouseup 1; sweep 30 -6 0
    [ $((n % 2)) = 0 ] && { tap 70; sleep 1.5; }                                     # hop out again
  done
}
grab() { sleep $1; d=/tmp/g3c_$2; mkdir -p $d; n=0; while [ $n -lt 360 ] && [ -p $KP ]; do cp $R/x/Xvfb_screen0 $d/f$(printf %03d $n).xwd 2>/dev/null; n=$((n + 1)); sleep .07; done   # 30 s clip (Dan 12/02)
  tar cf - -C /tmp g3c_$2 | gzip -1 > /tmp/g3clips/$2.tgz.part && mv /tmp/g3clips/$2.tgz.part /tmp/g3clips/$2.tgz; rm -rf $d; echo "CLIP $2 $n frames $(du -k /tmp/g3clips/$2.tgz | cut -f1) KB" >> /tmp/g3grabs.log; }
for r in "$@"; do
  set -- $r; lab=$1; m=$2; shift 2
  player & P=$!; grab 120 $lab & G=$!
  env "$@" timeout 300 sh ext/gta3/run.sh $m 210 > /tmp/g3_$lab.txt 2>&1
  kill $P 2>/dev/null; wait $G 2>/dev/null
  { echo "== $lab $m $*"; grep -aE "^(PLAY|DRAWN|ANTIGHOST|ZOMBIE|\?)" /tmp/g3_$lab.txt | cut -c1-900; grep "CLIP $lab " /tmp/g3grabs.log; } >> $L
  sleep 4
done; echo G3DONE >> $L; [ -f menu_at_boot ] && ! pidof fsrvk >/dev/null && DEK_BOOT=0 nohup sh mu_dek.sh >/dev/null 2>&1 </dev/null &
