#!/bin/sh
# mu_brwzr.sh: busybox-only MCP client for brwzr-tower (Dan 2026-12-12), so a mu-tiny node's local LLM loop
# (mu-tiny-llm, or the normal boot that follows mu-tiny-asm's R2 bench) can call the agents' Brave on Tower.
# No curl/jq/python needed: busybox wget speaks the MCP streamable-HTTP transport.
#
#   sh mu_brwzr.sh probe                      # one round trip, prints latency; exit 0 = reachable
#   sh mu_brwzr.sh tools                      # list tool names
#   sh mu_brwzr.sh call <tool> '<json args>'  # e.g. call browser_navigate '{"url":"https://www.ebay.com/itm/1"}'
#   sh mu_brwzr.sh go <url>                   # navigate, print the page snapshot (MCP JSON)
#
# Access is gated on Tower (brwzr-fw allowlist) and on the USG (lab -> home LAN reject). Until both are opened for the
# lab, probe prints UNREACHABLE and exits 2; nothing else on the node depends on it.
U=${BRWZR_URL:-http://192.168.1.2:8931/mcp}
S=/tmp/mu_brwzr.sid; H=/tmp/mu_brwzr.hdr; T=${BRWZR_TIMEOUT:-20}

post() {   # $1 = JSON body; prints the response body (SSE "data:" lines unwrapped)
  sid=""; [ -s "$S" ] && sid="--header=Mcp-Session-Id: $(cat "$S")"
  wget -q -S -T "$T" -O - --header='Content-Type: application/json' \
    --header='Accept: application/json, text/event-stream' ${sid:+"$sid"} --post-data="$1" "$U" 2>"$H" |
    sed -n 's/^data: //p; /^{/p'
}
init() {
  rm -f "$S"
  post '{"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"mu_brwzr","version":"1"}}}' >/dev/null || return 1
  sed -n 's/^ *[Mm]cp-[Ss]ession-[Ii]d: *//p' "$H" | tr -d '\r' | head -1 > "$S"
  [ -s "$S" ] || return 1
  post '{"jsonrpc":"2.0","method":"notifications/initialized"}' >/dev/null
  return 0
}
rpc() {    # $1 = method, $2 = params JSON; re-inits once if the session is gone
  [ -s "$S" ] || init || { echo "UNREACHABLE $U" >&2; exit 2; }
  out=$(post "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":$2}")
  if [ -z "$out" ]; then init || { echo "UNREACHABLE $U" >&2; exit 2; }; out=$(post "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":$2}"); fi
  printf '%s\n' "$out"
}

case "$1" in
  probe) ms() { awk '{printf "%d", $1*1000}' /proc/uptime; }; t0=$(ms); rm -f "$S"
         init || { echo "UNREACHABLE $U"; exit 2; }
         echo "brwzr OK $U session=$(cut -c1-8 "$S") init_ms=$(( $(ms) - t0 ))" ;;
  tools) rpc tools/list '{}' | grep -o '"name":"[a-z_]*"' | cut -d'"' -f4 ;;
  call)  a=${3:-'{}'}; rpc tools/call "{\"name\":\"$2\",\"arguments\":$a}" ;;
  go)    rpc tools/call "{\"name\":\"browser_navigate\",\"arguments\":{\"url\":\"$2\"}}" ;;
  *)     sed -n '2,12s/^# \{0,1\}//p' "$0"; exit 1 ;;
esac
