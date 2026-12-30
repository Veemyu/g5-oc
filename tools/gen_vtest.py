#!/usr/bin/env python3
"""Generate PowerPC 970 instruction-mix loops with fixed registers (one asm block each).

    python3 tools/gen_vtest.py NAME=PATTERN [...]     writes tools/g5-vtest.c (benchmark)
    python3 tools/gen_vtest.py --burn PATTERN         writes tools/g5-pburn-loop.h (for g5-pburn.c)

PATTERN is 4 letters per dispatch group, repeated to 12 groups per loop body:
  F fnmsub   (FPU)               V vnmsubfp (AltiVec float)   P vperm (AltiVec permute)
  I add      (integer)           L lvx      (load from L1)    S stvx  (store to L1)
Registers: FPU chains f0-f23 (constant f24), AltiVec chains v0-v11 (constant v12,
permute control v13, permute chains v14-v17, load targets v18-v19), integer chains
r14-r21, L1 pointers r22-r25. The compiler saves the non-volatile ones.

The benchmark runs as  g5-vtest NAME SECONDS ID  and appends "NAME ID cycles/group"
to /tmp/oc-vtest.out, using hw.cpufrequency as the clock.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CLOBBERS = ([f"f{i}" for i in range(25)] + [f"v{i}" for i in range(20)] +
            [f"r{i}" for i in range(14, 27)] + ["ctr", "memory"])


def loop_lines(pattern):
    groups = [pattern[i:i + 4] for i in range(0, len(pattern), 4)]
    groups = (groups * 12)[:12]
    k = dict(f=0, v=0, p=0, i=0, l=0, s=0)
    out = []
    for g in groups:
        for ch in g:
            if ch == "F":
                a = k['f'] % 24; k['f'] += 1
                out.append(f"fnmsub f{a},f{a},f{a},f24")
            elif ch == "V":
                a = k['v'] % 12; k['v'] += 1
                out.append(f"vnmsubfp v{a},v{a},v{a},v12")
            elif ch == "P":
                p = 14 + k['p'] % 4; k['p'] += 1
                out.append(f"vperm v{p},v{p},v{(k['v'] + 5) % 12},v13")
            elif ch == "I":
                a, b = 14 + k['i'] % 8, 14 + (k['i'] + 1) % 8; k['i'] += 1
                out.append(f"add r{a},r{a},r{b}")
            elif ch == "L":
                t, b = 18 + k['l'] % 2, 22 + k['l'] % 4; k['l'] += 1
                out.append(f"lvx v{t},0,r{b}")
            elif ch == "S":
                b = 22 + (k['s'] + 2) % 4; k['s'] += 1
                out.append(f"stvx v{(k['v'] + 7) % 12},0,r{b}")
            else:
                raise SystemExit(f"unknown letter {ch}")
    return out


def burn_function(name, pattern):
    """C function: load state, run n loop bodies, store the state back."""
    pre = ["mr r26,%0"] + [f"lfd f{i},{8 * i}(r26)" for i in range(25)]
    pre += ["mr r26,%1"] + sum(([f"lvx v{i},0,r26", "addi r26,r26,16"] for i in range(14)), [])
    pre += [f"lvx v{14 + i},0,r26" if i == 0 else f"vor v{14 + i},v14,v14" for i in range(4)]
    pre += ["mr r26,%2"] + [f"lwz r{14 + i},{4 * i}(r26)" for i in range(8)]
    pre += ["mr r22,%3", "addi r23,r22,128", "addi r24,r22,256", "addi r25,r22,384", "vor v18,v13,v13",
            "vor v19,v13,v13", "mtctr %4", "1:"]
    loop = loop_lines(pattern) + ["bdnz 1b"]
    post = ["mr r26,%0"] + [f"stfd f{i},{8 * i}(r26)" for i in range(24)]
    post += ["mr r26,%1"] + sum(([f"stvx v{i},0,r26", "addi r26,r26,16"] for i in range(12)), [])
    post += ["addi r26,r26,32"] + sum(([f"stvx v{14 + i},0,r26", "addi r26,r26,16"] for i in range(4)), [])
    post += ["mr r26,%2"] + [f"stw r{14 + i},{4 * i}(r26)" for i in range(8)]
    text = "\\n\\t".join(pre + loop + post)
    clob = ", ".join(f'"{c}"' for c in CLOBBERS)
    return (f"/* {pattern} */\n"
            f"static void burn_{name}(double *fs, vector float *vs, unsigned int *ints,\n"
            f"                        unsigned int *l1, long n)\n{{\n"
            f"    __asm__ __volatile__(\"{text}\"\n"
            f"        : : \"b\"(fs), \"b\"(vs), \"b\"(ints), \"b\"(l1), \"r\"(n)\n"
            f"        : {clob});\n}}\n")


STATE = r'''
/* State for one burn: fs[0..23] FPU chains, fs[24] constant 1.99; vs[0..11] AltiVec
 * chains, vs[12] constant, vs[13] permute control (also the permute seed), vs[14..17]
 * permute chains; ints[0..7] integer chains; l1: 4 KB the loads and stores use. */
struct burnstate {
    double fs[25];
    vector float vs[18];
    unsigned int ints[8];
    unsigned int l1[1024] __attribute__((aligned(128)));
};

static void burn_seed(struct burnstate *b)
{
    float *v = (float *)b->vs;
    unsigned char *ctl = (unsigned char *)&b->vs[13];
    unsigned int x = 12345;
    int i;

    for (i = 0; i < 24; i++) {
        x = x * 1664525u + 1013904223u;
        b->fs[i] = (x >> 8) / 8388608.0 * 1.9 - 0.95;
    }
    b->fs[24] = 1.99;
    for (i = 0; i < 48; i++) {
        x = x * 1664525u + 1013904223u;
        v[i] = (float)((x >> 8) / 8388608.0 * 1.9 - 0.95);
    }
    for (i = 48; i < 52; i++)
        v[i] = 1.99f;
    for (i = 0; i < 16; i++)
        ctl[i] = (unsigned char)((i * 7 + 3) & 31);
    for (i = 14; i < 18; i++)
        b->vs[i] = b->vs[13];
    for (i = 0; i < 8; i++)
        b->ints[i] = 0x9e3779b9u * (unsigned int)(i + 1);
    for (i = 0; i < 1024; i++) {
        x = x * 1664525u + 1013904223u;
        b->l1[i] = x;
    }
}
'''

VTEST_HEAD = r'''/* g5-vtest: instruction-mix benchmark for the PowerPC 970, generated by gen_vtest.py. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <sys/time.h>

#define BODIES 1000000L

static double now(void)
{
    struct timeval tv;

    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}
'''

VTEST_MAIN = r'''
int main(int argc, char **argv)
{{
    static struct burnstate b;
    unsigned long long freq = 0;
    size_t size = sizeof freq;
    double t, end, hz;
    long n = 0;
    int found = 0;
    FILE *f;

    if (argc < 4) {{
        fprintf(stderr, "usage: %s NAME SECONDS ID\n", argv[0]);
        return 2;
    }}
    burn_seed(&b);
    sysctlbyname("hw.cpufrequency", &freq, &size, NULL, 0);
    hz = freq ? (double)freq : 2e9;
    t = now();
    end = t + atof(argv[2]);
{dispatch}
    if (!found) {{
        fprintf(stderr, "unknown NAME %s\n", argv[1]);
        return 2;
    }}
    t = now() - t;
    if ((f = fopen("/tmp/oc-vtest.out", "a"))) {{
        fprintf(f, "%s %s %.3f\n", argv[1], argv[3], t * hz / n / 12.0);
        fclose(f);
    }}
    return 0;
}}
'''


def main():
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    if args[0] == "--burn":
        pat = args[1]
        out = os.path.join(HERE, "g5-pburn-loop.h")
        text = ("/* Generated by gen_vtest.py --burn " + pat + "; do not edit. */\n" + STATE +
                "\n#define BURN_PATTERN \"" + pat + "\"\n" + burn_function("loop", pat))
        open(out, "w").write(text)
        print("wrote", out)
        return
    variants = [a.split("=", 1) for a in args]
    parts = [VTEST_HEAD, STATE]
    for name, pat in variants:
        if len(pat) % 4:
            raise SystemExit(f"{name}: pattern length must be a multiple of 4")
        parts.append(burn_function(name, pat))
    dispatch = "\n".join(
        f'    if (!strcmp(argv[1], "{n}")) {{\n        found = 1;\n'
        f'        while (now() < end) {{\n            burn_{n}(b.fs, b.vs, b.ints, b.l1, BODIES);\n'
        f'            n += BODIES;\n        }}\n    }}' for n, _ in variants)
    parts.append(VTEST_MAIN.format(dispatch=dispatch))
    out = os.path.join(HERE, "g5-vtest.c")
    open(out, "w").write("".join(parts))
    print("wrote", out, "variants:", " ".join(n for n, _ in variants))


if __name__ == "__main__":
    main()
