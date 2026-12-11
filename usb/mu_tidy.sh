#!/bin/sh
# mu_tidy.sh [--need MB]: free Docker space between jobs (Dan 12/10: "space clear and pull between jobs and push results").
# A stick's Docker root sits on the MU-TINY data partition (7 GB, models + apk cache too), so leftover images from one test
# starve the next (Inspiron 12/10: 0 bytes free with the 1.2 GB llama.cpp:server image idle). Removes stopped containers and
# every image that no running container uses, except MU_KEEP; each job pulls (or loads from a deck file) what it needs when
# it starts. Prints "TIDY docker free A -> B MB". With --need MB: exit 2 (TIDY_SHORT) if still under MB free afterwards.
# mu_job.sh step() runs it after every job (MU_TIDY=0 turns that off). Run as root.
set -u
KEEP=${MU_KEEP:-"mu/llm-vk:edge alpine:edge"}
R=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null) || { echo "TIDY no docker"; exit 0; }
free() { df -m "$R" | awk 'NR==2{print $4}'; }
a=$(free)
docker container prune -f >/dev/null 2>&1
used=" $KEEP $(docker ps --format '{{.Image}}' | tr '\n' ' ') "
for n in $(docker images --format '{{.Repository}}:{{.Tag}}' | grep -v '<none>'); do
	case "$used" in *" $n "*) continue ;; esac
	docker rmi "$n" >/dev/null 2>&1 && echo "TIDY rmi $n"
done
docker image prune -f >/dev/null 2>&1	# untagged layers
b=$(free); echo "TIDY docker free $a -> $b MB ($R)"
[ "${1:-}" = --need ] && [ "$b" -lt "${2:-0}" ] && { echo "TIDY_SHORT need ${2} MB, have $b"; exit 2; }
exit 0
