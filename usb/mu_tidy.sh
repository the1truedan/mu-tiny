#!/bin/sh
# mu_tidy.sh [--need MB]: free Docker space between jobs (Dan 12/10: "space clear and pull between jobs and push results").
# Never touches a service container or the image of any container that still exists.
# A stick's Docker root sits on the MU-TINY data partition (7 GB, models + apk cache too), so leftover images from one test
# starve the next (Inspiron 12/10: 0 bytes free with the 1.2 GB llama.cpp:server image idle). Removes stopped one-off containers and
# every image that no existing container uses, except MU_KEEP; each job pulls (or loads from a deck file) what it needs when
# it starts. Prints "TIDY docker free A -> B MB". With --need MB: exit 2 (TIDY_SHORT) if still under MB free afterwards.
# mu_job.sh step() runs it after every job (MU_TIDY=0 turns that off). Run as root.
set -u
# .no_tidy next to this script = never tidy on this host (service boxes such as the NUC: pihole, LiteLLM; Dan 12/10)
[ -f "$(cd "$(dirname "$0")" && pwd)/.no_tidy" ] && { echo "TIDY off on this host (.no_tidy)"; exit 0; }
KEEP=${MU_KEEP:-"mu/llm-vk:edge alpine:edge mu-tiny:latest mu-tiny:0.2.2"}	# mu-tiny is the node runtime; smoke and tinygrad jobs need it (12/14: tidy removed it on the Dell)
R=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null) || { echo "TIDY no docker"; exit 0; }
free() { df -m "$R" | awk 'NR==2{print $4}'; }
a=$(free)
# stopped one-off containers only: a service container (restart policy set, e.g. the Asus tdarr-node, unless-stopped) stays
# even when stopped, and so does its image (Dan 12/10: tidy must not eat the 5.2 GB Tdarr node)
for c in $(docker ps -aq --filter status=exited --filter status=created --filter status=dead); do
	[ "$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$c" 2>/dev/null)" = no ] && docker rm "$c" >/dev/null 2>&1
done
used=" $KEEP $(docker ps -a --format '{{.Image}}' | tr '\n' ' ') "
for n in $(docker images --format '{{.Repository}}:{{.Tag}}' | grep -v '<none>'); do
	case "$used" in *" $n "*) continue ;; esac
	docker rmi "$n" >/dev/null 2>&1 && echo "TIDY rmi $n"
done
docker image prune -f >/dev/null 2>&1	# untagged layers
b=$(free); echo "TIDY docker free $a -> $b MB ($R)"
[ "${1:-}" = --need ] && [ "$b" -lt "${2:-0}" ] && { echo "TIDY_SHORT need ${2} MB, have $b"; exit 2; }
exit 0
