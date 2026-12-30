#!/bin/sh
# Self-checking RAM / processor-bus / L2 test, one process per CPU by default.
# Copy the source first, then start (both from the Mac):
#
#     ssh g5 'cat > /tmp/oc-mburn.c' < tools/g5-mburn.c
#     ssh g5 'sh -s [SECONDS] [MB] [PROCESSES] [build]' < tools/g5-mburn.sh
#
# MB is per process (default 448). Keep PROCESSES x MB well below the free memory
# (vm_stat), or the buffers get paged out and the test measures the disk.
# "build" only compiles. Status: /tmp/oc-mburn-<n>.count, .log, .pid. Stop early:
#     kill $(cat /tmp/oc-mburn-*.pid)
DURATION=${1:-900}
MB=${2:-448}
NPROC=${3:-2}
gcc -std=gnu99 -O2 -mcpu=970 -faltivec -Wall -Wextra -o /tmp/oc-mburn /tmp/oc-mburn.c || exit 1
[ "$4" = build ] && { echo "built /tmp/oc-mburn"; exit 0; }
rm -f /tmp/oc-mburn-*.count /tmp/oc-mburn-*.log /tmp/oc-mburn-*.pid
n=1
while [ $n -le "$NPROC" ]; do
  nohup /tmp/oc-mburn $n "$DURATION" "$MB" >/dev/null 2>&1 &
  echo $! > /tmp/oc-mburn-$n.pid
  n=$((n + 1))
done
END=$(( $(date +%s) + DURATION ))
echo "started: $NPROC x $MB MB, pids $(cat /tmp/oc-mburn-*.pid | tr '\n' ' ')ends $(date -r $END +%T)"
