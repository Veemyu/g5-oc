#!/bin/sh
# Self-checking CPU load for the G5: two MD5 loops (one per CPU) over a 64 MB file,
# compared with a reference hash. Stops by itself after DURATION seconds.
# Logs: /tmp/oc-load-<n>.log (mismatches), /tmp/oc-load-<n>.count ("passes mismatches").
DURATION=${1:-600}
dd if=/dev/urandom of=/tmp/oc-load.bin bs=1m count=64 2>/dev/null || exit 1
REF=$(md5 -q /tmp/oc-load.bin)
echo "$REF" > /tmp/oc-load.ref
END=$(( $(date +%s) + DURATION ))
for n in 1 2; do
  : > /tmp/oc-load-$n.log
  nohup sh -c "i=0; bad=0; while [ \$(date +%s) -lt $END ]; do
      h=\$(md5 -q /tmp/oc-load.bin); i=\$((i+1))
      if [ \"\$h\" != \"$REF\" ]; then bad=\$((bad+1)); echo \"\$(date +%T) MISMATCH \$h\" >> /tmp/oc-load-$n.log; fi
      echo \"\$i \$bad\" > /tmp/oc-load-$n.count
    done" > /dev/null 2>&1 &
  echo $! > /tmp/oc-load-$n.pid
done
echo "started: ref $REF, pids $(cat /tmp/oc-load-1.pid) $(cat /tmp/oc-load-2.pid), ends $(date -r $END +%T)"
