#!/bin/sh
# GTA III with Enter taps through the key pipe + mid-run grabs (Dan 12/11 screenshot ask)
cd /media/mudata/mu; export DEK_HOLD=1; R=/run/mu_cdr; KP=$R/x/keys; rm -f /tmp/g3k_*.xwd
tap() { [ -p $KP ] && { echo "$1 1" > $KP; sleep .15; echo "$1 0" > $KP; }; }
( sleep 25; cp $R/x/Xvfb_screen0 /tmp/g3k_25.xwd; for i in 1 2 3 4 5 6; do tap 28; sleep 5; done; cp $R/x/Xvfb_screen0 /tmp/g3k_60.xwd
  for i in 1 2 3 4; do tap 57; sleep 1; tap 28; sleep 4; done; cp $R/x/Xvfb_screen0 /tmp/g3k_85.xwd; sleep 10; cp $R/x/Xvfb_screen0 /tmp/g3k_95.xwd ) &
RES=640x480 timeout 200 sh ext/gta3/run.sh fsr1 100 > /tmp/g3k.log 2>&1
grep -aE "^(PLAY|DRAWN)" /tmp/g3k.log | cut -c1-200; docker ps -a 2>/dev/null | head -3; DEK_BOOT=0 nohup sh mu_dek.sh >/dev/null 2>&1 </dev/null & echo G3K_DONE
