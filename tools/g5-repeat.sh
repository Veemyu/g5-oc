#!/bin/sh
# Self-checking test with real programs: runs them again and again, one at a time on
# each CPU, and compares what they print with the right result, byte for byte.
#
# The other tests here are short, regular loops that keep one unit as busy as possible.
# A compiler or a packer branches all the time and jumps about in memory. It draws less
# power, but it can go wrong at a clock at which the loops still pass.
#
#     sh g5-repeat.sh reference DIR           once, AT THE STOCK CLOCK: notes what is right
#     sh g5-repeat.sh check DIR [SECONDS]     after a change (default 600)
#
# DIR is a directory of its own for this. Every DIR/NAME.work in it is a shell script that
# prints the same every time it runs; it gets an empty directory to work in. DIR is in
# $WORK. "reference" makes three if there are none: gcc on a large C file, gzip and bzip2.
# Add your own for programs that matter to you.
#
# check returns 0 if all results were right and 1 if not. It names the first wrong bytes
# and what they should be, as a flipped bit is the usual thing. Results: DIR/found.<cpu>,
# of the last run only. The first ten or so wrong outputs of every run are kept whole in
# DIR/wrong/<date>-<time>/; delete them yourself. Ctrl-C stops it.
command=$1 dir=$2
[ -n "$dir" ] && [ -d "$dir" -o "$command" = reference ] ||
    { sed -n '2,/^command=/p' "$0" 2>/dev/null | sed '$d;s/^# \{0,1\}//'; exit 2; }
mkdir -p "$dir" || exit 2
WORK=`cd "$dir" && pwd`
export WORK
mhz() { echo "`sysctl -n hw.cpufrequency` / 1000000" | bc; }

# run NAME SCRATCH: what the work prints, in SCRATCH.out.
run() {
    rm -rf "$2"
    mkdir -p "$2" || return 1
    (cd "$2" && sh "$WORK/$1.work") >"$2.out" 2>/dev/null
}

if [ "$command" = reference ]; then
    if ! ls "$WORK"/*.work >/dev/null 2>&1; then
        # Many small functions, no two alike, for the compiler to think about.
        awk 'BEGIN {
            print "static int t[4096];"
            for (i = 0; i < 400; i++) {
                a = i * 7919 % 4093; b = i * 104729 % 251 + 3; c = i * 31 % 13 + 2
                printf "int f%d(int x, const int *p)\n{\n    int i, s = %d;\n", i, a
                printf "    for (i = 0; i < %d; i++) {\n        switch ((x + i) %% %d) {\n", b, c
                for (k = 0; k < c; k++)
                    printf "        case %d: s %s p[(s ^ i * %d) & 4095]; break;\n", k,
                        k % 3 ? "+=" : k % 2 ? "^=" : "-=", a + k
                printf "        }\n        if (s > %d) s -= t[i & %d] * %d;\n    }\n", a * b, b, c
                printf "    return s %s;\n}\n", i ? "+ f" (i * 37 % i) "(s, p)" : ""
            }
        }' >"$WORK/large.c"
        echo 'gcc -std=gnu99 -O2 -mcpu=970 -w -S -o - "$WORK/large.c"' >"$WORK/compile.work"
        echo 'gzip -9 -c <"$WORK/large.c"' >"$WORK/gzip.work"
        echo 'bzip2 -9 -c <"$WORK/large.c"' >"$WORK/bzip2.work"
    fi
    echo "noting what is right, at `mhz` MHz"
    for w in "$WORK"/*.work; do
        name=`basename "$w" .work`
        run "$name" "$WORK/scratch" && [ -s "$WORK/scratch.out" ] ||
            { echo "$name: failed or printed nothing"; exit 1; }
        mv "$WORK/scratch.out" "$WORK/$name.right"
        for n in 1 2 3 4; do
            run "$name" "$WORK/scratch"
            cmp -s "$WORK/scratch.out" "$WORK/$name.right" ||
                { echo "$name: two runs differ, so it is of no use here, or this clock is not"; exit 1; }
        done
        echo "$name: `wc -c <"$WORK/$name.right" | tr -d ' '` bytes, the same five times"
    done
    rm -rf "$WORK/scratch" "$WORK/scratch.out"
    exit 0
fi

[ "$command" = check ] || { echo "reference or check?"; exit 2; }
ls "$WORK"/*.right >/dev/null 2>&1 ||
    { echo "first, at the stock clock: sh g5-repeat.sh reference DIR"; exit 2; }
seconds=${3:-600}
begun=`date +%s`
end=$((begun + seconds))
cpus=`sysctl -n hw.ncpu`
rm -f "$WORK"/found.*
kept="$WORK/wrong/`date +%Y%m%d-%H%M%S`"

# differences OUTPUT RIGHT: the first three wrong bytes, how many there are, the sizes if
# they are not the same.
differences() {
    bytes=`cmp -l "$1" "$2" 2>/dev/null | awk '
        function number(octal,   i, n) {
            for (i = 1; i <= length(octal); i++) n = n * 8 + substr(octal, i, 1)
            return n
        }
        NR <= 3 { printf("%sbyte %d is 0x%02x, not 0x%02x", (NR > 1) ? "; " : "", $1,
                         number($2), number($3)) }
        NR > 1000 { exit }
        END { if (NR > 3) printf("; %s bytes differ", (NR > 1000) ? "over 1000" : NR) }'`
    size=`wc -c <"$1" | tr -d ' '` full=`wc -c <"$2" | tr -d ' '`
    [ "$size" = "$full" ] || bytes="$bytes${bytes:+; }$size bytes long, not $full"
    # Nothing, though the status was 0: then the first comparison was wrong, not the output.
    echo "${bytes:-the output is right when compared again}"
}

# Goes round all the work; each CPU begins with another one.
work() {
    skip=$1
    while :; do
        for right in "$WORK"/*.right; do
            [ $skip = 0 ] || { skip=$((skip - 1)); continue; }
            [ `date +%s` -lt $end ] || { rm -rf "$WORK/cpu$1" "$WORK/cpu$1.out"; return; }
            name=`basename "$right" .right`
            run "$name" "$WORK/cpu$1"
            status=$?
            seconds=$((`date +%s` - begun))
            result=ok
            if [ $status != 0 ] || ! cmp -s "$WORK/cpu$1.out" "$right"; then
                result="MISMATCH, status $status, `differences "$WORK/cpu$1.out" "$right"`"
                mkdir -p "$kept"
                [ `ls "$kept" | wc -l` -ge 10 ] ||
                    mv "$WORK/cpu$1.out" "$kept/$name.${seconds}s.cpu$1"
            fi
            echo "$seconds s, $name: $result" >>"$WORK/found.$1"
        done
    done
}

echo "`mhz` MHz, $cpus CPUs, $seconds seconds"
n=0
while [ $n -lt $cpus ]; do
    work $n &
    n=$((n + 1))
done
trap 'kill `jobs -p` 2>/dev/null; echo stopped; exit 2' 2 15
count() { cat "$WORK"/found.* 2>/dev/null | grep -c "$1"; }
told=0 minute=0
while [ -n "`jobs -r`" ]; do
    sleep 2
    wrong=`count MISMATCH`
    if [ $wrong -gt $told ]; then       # at once
        cat "$WORK"/found.* | grep MISMATCH | sort -n | tail -$((wrong - told))
        told=$wrong
    fi
    if [ $(((`date +%s` - begun) / 60)) -gt $minute ]; then
        minute=$(((`date +%s` - begun) / 60))
        echo "after $minute min: `count .` results, $wrong wrong"
    fi
done
wrong=`count MISMATCH`
echo "`count .` results at `mhz` MHz, $wrong wrong"
[ $wrong = 0 ] || echo "`ls "$kept" | wc -l | tr -d ' '` wrong outputs kept in $kept"
[ $wrong = 0 ]
