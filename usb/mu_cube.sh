#!/bin/sh
# mu_cube.sh: the µ cube bitmap (same picture as the GRUB background) on the panel between the PWNED screen and the menu,
# text cursor off, so the end user never sees a terminal (Dan 12/02). mu_cube.fb = 1376x768 BGRX (fb0 stride 5504; Acer).
M=$(cd "$(dirname "$0")" && pwd)
echo 0 > /sys/class/graphics/fbcon/cursor_blink 2>/dev/null; printf '\033[?25l\033[2J' > /dev/tty1 2>/dev/null
[ "$(cat /sys/class/graphics/fb0/stride 2>/dev/null)" = 5504 ] && cat "$M/mu_cube.fb" > /dev/fb0 2>/dev/null
sleep ${CUBE_HOLD:-3}
