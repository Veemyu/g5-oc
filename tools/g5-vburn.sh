#!/bin/sh
# Self-checking FPU (DGEMM) and AltiVec (SGEMM) load on both CPUs of the G5.
# Copy the source first, then start (both from the Mac):
#
#     ssh g5 'cat > /tmp/oc-vburn.c' < tools/g5-vburn.c
#     ssh g5 'sh -s [SECONDS] [N] [build]' < tools/g5-vburn.sh
#
# "build" only compiles (Xcode 2.5 gcc on the G5). Otherwise one single-threaded
# process per CPU runs for SECONDS (default 900) and stops by itself.
# Status: /tmp/oc-vburn-<n>.count, .log (MISMATCH lines), .pid. Stop early:
#     kill $(cat /tmp/oc-vburn-*.pid)
DURATION=${1:-900}
N=${2:-768}
gcc -std=c99 -O2 -mcpu=970 -Wall -Wextra -o /tmp/oc-vburn /tmp/oc-vburn.c \
    -framework Accelerate || exit 1
[ "$3" = build ] && { echo "built /tmp/oc-vburn"; exit 0; }
rm -f /tmp/oc-vburn-1.* /tmp/oc-vburn-2.*
for n in 1 2; do
  VECLIB_MAXIMUM_THREADS=1 nohup /tmp/oc-vburn $n "$DURATION" "$N" >/dev/null 2>&1 &
  echo $! > /tmp/oc-vburn-$n.pid
done
END=$(( $(date +%s) + DURATION ))
echo "started: pids $(cat /tmp/oc-vburn-1.pid) $(cat /tmp/oc-vburn-2.pid), N $N, ends $(date -r $END +%T)"
