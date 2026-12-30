/* g5-pburn: self-checking "power virus" for the PowerPC 970 (Power Mac G5, Tiger).
 *
 *     g5-pburn ID SECONDS
 *
 * Version 3. The loop comes from g5-pburn-loop.h (gen_vtest.py --burn): three
 * dispatch groups, repeated, chosen by measuring the watts of many mixes on this G5
 * (FINDINGS 20.1):
 *   fnmsub fnmsub vnmsubfp vperm | fnmsub fnmsub lvx add | fnmsub fnmsub vnmsubfp stvx
 * Both FPUs, the AltiVec float and permute units, an integer unit and both load/store
 * units (L1) are busy; everything stays in registers and the 4 KB L1 buffer.
 *
 * FPU and AltiVec float chains run x -> 1.99 - x*x (chaotic: one wrong bit spreads),
 * the permute chains mix the AltiVec results, the integer chains add each other.
 * Each pass restarts from the same seeds and must end in the same hash as the first.
 * Files:
 *   /tmp/oc-pburn-ID.count  "passes mismatches gflops" (rewritten per pass)
 *   /tmp/oc-pburn-ID.log    reference hash, chains at a fixed point, MISMATCH lines
 * Build: gcc -std=gnu99 -O2 -mcpu=970 -faltivec (with g5-pburn-loop.h next to it) */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#include "g5-pburn-loop.h"

#define ITER 20000000L               /* loop bodies per pass, ~0.16 s at 2 GHz */
#define FLOPS_PER_BODY (24 * 2 + 8 * 8)

static double now(void)
{
    struct timeval tv;

    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}

#define FOLD(x) h = (h ^ (x)) * 1099511628211ULL;

static uint64_t pass(struct burnstate *b, int *fixed)
{
    uint64_t h = 1469598103934665603ULL;
    const float *v = (const float *)b->vs;
    const unsigned char *p = (const unsigned char *)&b->vs[14];
    int i;

    burn_seed(b);
    burn_loop(b->fs, b->vs, b->ints, b->l1, ITER);
    *fixed = 0;
    for (i = 0; i < 24; i++) {
        union { double d; uint64_t u; } u;

        u.d = b->fs[i];
        FOLD(u.u)
        if (!isfinite(u.d) || 1.99 - u.d * u.d == u.d)
            (*fixed)++;
    }
    for (i = 0; i < 48; i++) {
        union { float f; uint32_t u; } u;

        u.f = v[i];
        FOLD(u.u)
        if (!isfinite(u.f) || (float)(1.99f - u.f * u.f) == u.f)
            (*fixed)++;
    }
    for (i = 0; i < 64; i++)
        FOLD(p[i])
    for (i = 0; i < 8; i++)
        FOLD(b->ints[i])
    return h;
}

static void note(const char *file, const char *text)
{
    FILE *f = fopen(file, "a");
    time_t t = time(NULL);
    char stamp[16];

    if (!f)
        return;
    strftime(stamp, sizeof stamp, "%H:%M:%S", localtime(&t));
    fprintf(f, "%s %s\n", stamp, text);
    fclose(f);
}

int main(int argc, char **argv)
{
    static struct burnstate b;
    char logname[64], countname[64], line[160];
    uint64_t h, ref = 0;
    long passes = 0, bad = 0;
    double end, t, gf = 0;
    int fixed;
    FILE *f;

    if (argc < 3) {
        fprintf(stderr, "usage: %s ID SECONDS\n", argv[0]);
        return 2;
    }
    end = now() + atof(argv[2]);
    snprintf(logname, sizeof logname, "/tmp/oc-pburn-%s.log", argv[1]);
    snprintf(countname, sizeof countname, "/tmp/oc-pburn-%s.count", argv[1]);
    while (now() < end) {
        t = now();
        h = pass(&b, &fixed);
        gf = (double)ITER * FLOPS_PER_BODY / (now() - t) / 1e9;
        if (!passes) {
            ref = h;
            snprintf(line, sizeof line, "v3 %s reference %016llx, chains at a fixed point %d of 72",
                     BURN_PATTERN, (unsigned long long)ref, fixed);
            note(logname, line);
        } else if (h != ref) {
            bad++;
            snprintf(line, sizeof line, "MISMATCH pass %ld: %016llx, reference %016llx",
                     passes + 1, (unsigned long long)h, (unsigned long long)ref);
            note(logname, line);
        }
        passes++;
        if ((f = fopen(countname, "w"))) {
            fprintf(f, "%ld %ld %.2f\n", passes, bad, gf);
            fclose(f);
        }
    }
    note(logname, "done");
    return 0;
}
