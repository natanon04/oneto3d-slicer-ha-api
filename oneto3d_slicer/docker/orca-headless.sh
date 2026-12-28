#!/bin/bash
# Headless OrcaSlicer: start Xvfb once, then exec the real Orca argv.
# Avoids xvfb-run "wait" hang when the wrapper is PID 1 under Docker/QEMU.
set -euo pipefail

DISP="${ORCA_XVFB_DISPLAY:-:99}"
num="${DISP#:}"
sock="/tmp/.X11-unix/X${num}"

if [ ! -S "$sock" ]; then
  Xvfb "$DISP" -screen 0 1280x1024x24 -nolisten tcp >/dev/null 2>&1 &
  for _ in $(seq 1 100); do
    if [ -S "$sock" ]; then
      break
    fi
    sleep 0.1
  done
  if [ ! -S "$sock" ]; then
    echo "orca-headless: Xvfb did not start on $DISP" >&2
    exit 1
  fi
fi

export DISPLAY="$DISP"
exec "$@"
