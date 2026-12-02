#!/bin/sh
# run.sh [fsr1|fsr3|fsr3ag] [seconds]: this game off the LAN share (see ../cdr/cdr_smb.sh).
exec sh "$(cd "$(dirname "$0")" && pwd)/../cdr/cdr_smb.sh" "$(cd "$(dirname "$0")" && pwd)" "$@"
