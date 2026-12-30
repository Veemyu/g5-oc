/* g5-pburn: self-checking "power virus" for the PowerPC 970 (Power Mac G5, Tiger).
 *
 *     g5-pburn ID SECONDS
 *
 * Version 2. The loop body is 12 dispatch groups of exactly four instructions:
 * two fnmsub (both FPUs), one vnmsubfp (AltiVec float) and one vperm (AltiVec
 * permute). The 970 dispatches four instructions per cycle, so this keeps the four
 * heaviest units busy every cycle: 12 cycles per body. Everything stays in
 * registers; nothing waits for memory.
 *
 * Every FPU and AltiVec float chain runs x -> 1.99 - x*x. The map is chaotic, so one
 * wrong bit spreads to the whole result, and unlike 2 - x*x it has no value that
 * rounding can get stuck on. The permute chains mix the AltiVec results. Each pass
 * restarts from the same seeds and must end in the same hash as the first pass.
 * Files:
 *   /tmp/oc-pburn-ID.count  "passes mismatches gflops" (rewritten per pass)
 *   /tmp/oc-pburn-ID.log    reference hash, fixed-point chains, MISMATCH lines
 * Build: gcc -std=gnu99 -O2 -mcpu=970 -faltivec */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#define ITER 20000000L               /* loop bodies per pass, ~0.12 s at 2 GHz */
#define FLOPS_PER_BODY (24 * 2 + 12 * 8)
#define C 1.99

static double fseed[24];
static float vseed[12][4] __attribute__((aligned(16)));
static unsigned char pseed[4][16] __attribute__((aligned(16)));
static unsigned char perm[16] __attribute__((aligned(16)));
static float vc[4] __attribute__((aligned(16))) = {(float)C, (float)C, (float)C, (float)C};
static float vout[12][4] __attribute__((aligned(16)));
static float vnext[12][4] __attribute__((aligned(16)));
static unsigned char pout[4][16] __attribute__((aligned(16)));

/* One dispatch group: f = c - f*f twice, v = c - v*v, p = perm(p, q). */
#define G(a, b, v, p, q) __asm__ __volatile__ (                              \
        "fnmsub %0,%0,%0,%4\n\tfnmsub %1,%1,%1,%4\n\t"                       \
        "vnmsubfp %2,%2,%2,%5\n\tvperm %3,%3,%6,%7"                          \
        : "+f"(a), "+f"(b), "+v"(v), "+v"(p)                                 \
        : "f"(c), "v"(two), "v"((vector unsigned char)(q)), "v"(ctl))

#define F24(X) X(0) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11) \
               X(12) X(13) X(14) X(15) X(16) X(17) X(18) X(19) X(20) X(21) X(22) X(23)
#define V12(X) X(0) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11)
#define DECL_F(i) double f##i = fseed[i];
#define DECL_V(i) vector float v##i = vec_ld(0, vseed[i]);
#define SAVE_V(i) vec_st(v##i, 0, vout[i]); vec_st(vec_nmsub(v##i, v##i, two), 0, vnext[i]);
#define FOLD(x) h = (h ^ (x)) * 1099511628211ULL;
#define FOLD_F(i) { union { double d; uint64_t u; } u_; u_.d = f##i; FOLD(u_.u)          \
                    if (!isfinite(f##i) || C - f##i * f##i == f##i) (*fixed)++; }

static double now(void)
{
    struct timeval tv;

    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}

static uint64_t pass(int *fixed)
{
    F24(DECL_F)
    V12(DECL_V)
    vector float two = vec_ld(0, vc);
    vector unsigned char ctl = vec_ld(0, perm);
    vector unsigned char p0 = vec_ld(0, pseed[0]), p1 = vec_ld(0, pseed[1]);
    vector unsigned char p2 = vec_ld(0, pseed[2]), p3 = vec_ld(0, pseed[3]);
    double c = C;
    uint64_t h = 1469598103934665603ULL;
    long k;
    int i;

    for (k = ITER; k != 0; k--) {
        G(f0, f1, v0, p0, v1);
        G(f2, f3, v1, p1, v2);
        G(f4, f5, v2, p2, v3);
        G(f6, f7, v3, p3, v4);
        G(f8, f9, v4, p0, v5);
        G(f10, f11, v5, p1, v6);
        G(f12, f13, v6, p2, v7);
        G(f14, f15, v7, p3, v8);
        G(f16, f17, v8, p0, v9);
        G(f18, f19, v9, p1, v10);
        G(f20, f21, v10, p2, v11);
        G(f22, f23, v11, p3, v0);
    }
    *fixed = 0;
    F24(FOLD_F)
    V12(SAVE_V)
    for (i = 0; i < 12 * 4; i++) {
        union { float f; uint32_t u; } u_;

        u_.f = vout[i / 4][i % 4];
        FOLD(u_.u)
        if (!isfinite(u_.f) || vnext[i / 4][i % 4] == u_.f)
            (*fixed)++;
    }
    vec_st(p0, 0, pout[0]);
    vec_st(p1, 0, pout[1]);
    vec_st(p2, 0, pout[2]);
    vec_st(p3, 0, pout[3]);
    for (i = 0; i < 64; i++)
        FOLD(pout[i / 16][i % 16])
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
    char logname[64], countname[64], line[160];
    uint32_t x = 12345;
    uint64_t h, ref = 0;
    long passes = 0, bad = 0;
    double end, t, gf = 0;
    int i, fixed;
    FILE *f;

    if (argc < 3) {
        fprintf(stderr, "usage: %s ID SECONDS\n", argv[0]);
        return 2;
    }
    end = now() + atof(argv[2]);
    snprintf(logname, sizeof logname, "/tmp/oc-pburn-%s.log", argv[1]);
    snprintf(countname, sizeof countname, "/tmp/oc-pburn-%s.count", argv[1]);
    for (i = 0; i < 24; i++) {
        x = x * 1664525u + 1013904223u;
        fseed[i] = (x >> 8) / 8388608.0 * 1.9 - 0.95;
    }
    for (i = 0; i < 48; i++) {
        x = x * 1664525u + 1013904223u;
        vseed[i / 4][i % 4] = (float)((x >> 8) / 8388608.0 * 1.9 - 0.95);
    }
    for (i = 0; i < 64; i++) {
        x = x * 1664525u + 1013904223u;
        pseed[i / 16][i % 16] = (unsigned char)(x >> 24);
    }
    for (i = 0; i < 16; i++)
        perm[i] = (unsigned char)((i * 7 + 3) & 31);
    while (now() < end) {
        t = now();
        h = pass(&fixed);
        gf = (double)ITER * FLOPS_PER_BODY / (now() - t) / 1e9;
        if (!passes) {
            ref = h;
            snprintf(line, sizeof line, "v2 reference %016llx, chains at a fixed point %d of 72",
                     (unsigned long long)ref, fixed);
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
