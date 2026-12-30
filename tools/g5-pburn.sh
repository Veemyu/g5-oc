#!/bin/sh
# Self-checking power virus (FPU + AltiVec + integer + load/store) on both CPUs.
# Copy the source first, then start (both from the Mac):
#
#     ssh g5 'cat > /tmp/oc-pburn.c' < tools/g5-pburn.c
#     ssh g5 'cat > /tmp/g5-pburn-loop.h' < tools/g5-pburn-loop.h
#     ssh g5 'sh -s [SECONDS] [build]' < tools/g5-pburn.sh
#
# "build" only compiles (Xcode 2.5 gcc on the G5). Otherwise one process per CPU
# runs for SECONDS (default 300) and stops by itself. Raise the CPU fans first.
# Status: /tmp/oc-pburn-<n>.count, .log (MISMATCH lines), .pid. Stop early:
#     kill $(cat /tmp/oc-pburn-*.pid)
DURATION=${1:-300}
gcc -std=gnu99 -O2 -mcpu=970 -faltivec -Wall -Wextra -o /tmp/oc-pburn /tmp/oc-pburn.c || exit 1
[ "$2" = build ] && { echo "built /tmp/oc-pburn"; exit 0; }
rm -f /tmp/oc-pburn-1.* /tmp/oc-pburn-2.*
for n in 1 2; do
  nohup /tmp/oc-pburn $n "$DURATION" >/dev/null 2>&1 &
  echo $! > /tmp/oc-pburn-$n.pid
done
END=$(( $(date +%s) + DURATION ))
echo "started: pids $(cat /tmp/oc-pburn-1.pid) $(cat /tmp/oc-pburn-2.pid), ends $(date -r $END +%T)"
