#!/bin/sh
# mu_fetch.sh: µ-tiny login banner (Dan 12/03). A C64 boot screen, the µ way: the PWNED top line, a PETSCII-style
# block µ in the mu-cube gold (#ffe29a -> #f0b429), neofetch lines in mu-cube cyan (#6ee7ff), READY. at the end.
# busybox sh only, no packages. Installed as /usr/local/bin/mu-fetch, called from /etc/profile.d/mu_fetch.sh on login;
# /etc/motd emptied (stock text kept in /etc/motd.alpine). MU_FETCH=0 skips it.
[ "${MU_FETCH:-1}" = 0 ] && exit 0
[ -t 1 ] || exit 0
e=$(printf '\033')
g() { printf '%s[38;2;%s;%s;%sm' "$e" "$1" "$2" "$3"; }
[ "$TERM" = dumb ] && g() { :; }
C=$(g 110 231 255); D=$(g 150 162 190); R="$e[0m"; B="$e[1m"
G1=$(g 255 226 154); G2=$(g 251 214 122); G3=$(g 247 202 96); G4=$(g 244 192 70); G5=$(g 240 180 41); G6=$(g 214 156 30)
kb() { awk -v k="$1" '$1==k":"{print $2}' /proc/meminfo; }
host=$(hostname 2>/dev/null || cat /etc/hostname)
os="Alpine $(cat /etc/alpine-release 2>/dev/null)"
kern=$(uname -r)
cpu=$(awk -F': *' '/model name/{print $2; exit}' /proc/cpuinfo | sed 's/(R)//g; s/(TM)//g; s/ CPU//; s/  */ /g')
[ -z "$cpu" ] && cpu=$(uname -m)
nc=$(grep -c ^processor /proc/cpuinfo)
gpu=""
for d in /sys/class/drm/card[0-9]*; do
  case "$d" in *-*) continue;; esac
  [ -e "$d/device/driver" ] || continue
  drv=$(basename "$(readlink "$d/device/driver")"); v=$(cat "$d/device/vendor" 2>/dev/null)
  case "$v" in 0x8086) n=Intel;; 0x10de) n=NVIDIA;; 0x1002) n=AMD;; *) n=$v;; esac
  gpu="${gpu:+$gpu, }$n ($drv)"
done
[ -z "$gpu" ] && gpu="none (headless)"
mt=$(kb MemTotal); ma=$(kb MemAvailable)
mem="$(( (mt - ma) / 1024 ))M / $(( mt / 1024 ))M"
up=$(awk '{s=int($1); d=int(s/86400); h=int(s%86400/3600); m=int(s%3600/60); if(d) printf "%dd ",d; printf "%dh %dm",h,m}' /proc/uptime)
ip=$(ip -4 -o addr show scope global 2>/dev/null | awk '{sub(/\/.*/,"",$4); print $4; exit}')
dsk=$(df -h / 2>/dev/null | awk 'NR==2{print $3" / "$2}')
role=$(cat /etc/mu_role 2>/dev/null); [ -z "$role" ] && role=node
printf "\n%s%s **** M.U.T.I.N.Y. V0.1 ****  µ'S ¬ Q'B'N'R%s\n" "$B" "$C" "$R"
printf '%s %sK RAM SYSTEM  %s BYTES FREE%s\n\n' "$C" "$mt" "$(( ma * 1024 ))" "$R"
i() { printf '%s%-7s%s %s%s' "$C$B" "$1" "$R$D" "$2" "$R"; }
printf '%s ██    ██    %s%s\n' "$G1" "$C$B${USER:-$(id -un)}@$host" "$R"
printf '%s ██    ██    %s\n' "$G2" "$(i os "$os")"
printf '%s ██    ██    %s\n' "$G3" "$(i kernel "$kern")"
printf '%s ██▄  ▄██▄   %s\n' "$G4" "$(i cpu "$cpu x$nc")"
printf '%s ███▀▀ ▀▀    %s\n' "$G5" "$(i gpu "$gpu")"
printf '%s ██          %s\n' "$G6" "$(i mem "$mem")"
printf '%s ██          %s\n' "$G6" "$(i disk "$dsk")"
printf '%s ▀▀          %s\n' "$G6" "$(i up "$up${ip:+   ip $ip}   role $role")"
printf '\n%sREADY.%s\n%s█%s\n\n' "$C" "$R" "$C" "$R"
