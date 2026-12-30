/* g5-pburn: self-checking "power virus" for the PowerPC 970 (Power Mac G5, Tiger).
 *
 *     g5-pburn ID SECONDS
 *
 * Keeps both FPUs (24 chains of fnmsub), the AltiVec float unit (12 chains of
 * vnmsubfp), the AltiVec permute unit (vperm on loaded vectors), the integer units
 * (xorshift, only as much as leaves dispatch slots for the FPUs) and the load/store units (L1 loads) busy at the same time, all in
 * registers and L1 so nothing waits for memory. Every chain runs the chaotic map
 * x -> 2 - x*x, so one wrong bit spreads to the whole result. Each pass restarts
 * from the same seeds and must end in the same hash as the first pass. Files:
 *   /tmp/oc-pburn-ID.count  "passes mismatches gflops" (rewritten per pass)
 *   /tmp/oc-pburn-ID.log    reference hash, stuck chains, MISMATCH lines
 * Build: gcc -std=gnu99 -O2 -mcpu=970 -faltivec */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#define ITER 20000000L               /* loop bodies per pass, ~0.15 s at 2 GHz */
#define FLOPS_PER_BODY (24 * 2 + 12 * 8)

static double fseed[24];
static float vseed[12][4] __attribute__((aligned(16)));
static uint32_t buf[1024] __attribute__((aligned(16)));    /* 4 KB, stays in L1 */
static unsigned char perm[16] __attribute__((aligned(16)));
static float vtwo[4] __attribute__((aligned(16))) = {2.0f, 2.0f, 2.0f, 2.0f};
static float vout[12][4] __attribute__((aligned(16)));

#define F24(X) X(0) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11) \
               X(12) X(13) X(14) X(15) X(16) X(17) X(18) X(19) X(20) X(21) X(22) X(23)
#define V12(X) X(0) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11)
#define DECL_F(i) double f##i = fseed[i];
#define STEP_F(i) f##i = 2.0 - f##i * f##i;
#define DECL_V(i) vector float v##i = vec_ld(0, vseed[i]);
#define STEP_V(i) v##i = vec_nmsub(v##i, v##i, two);
#define SAVE_V(i) vec_st(v##i, 0, vout[i]);
#define FOLD(x) h = (h ^ (x)) * 1099511628211ULL;
#define FOLD_F(i) { union { double d; uint64_t u; } c; c.d = f##i; FOLD(c.u) if (f##i == -2.0 || !isfinite(f##i)) (*stuck)++; }

static double now(void)
{
    struct timeval tv;

    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}

static uint64_t pass(int *stuck)
{
    F24(DECL_F)
    V12(DECL_V)
    vector float two = vec_ld(0, vtwo);
    vector unsigned char ctl = vec_ld(0, perm);
    vector unsigned char p0 = vec_ld(0, (unsigned char *)buf);
    vector unsigned char p1 = vec_ld(16, (unsigned char *)buf);
    uint32_t x0 = 0x9e3779b9u, acc = 0, o = 0;
    uint64_t h = 1469598103934665603ULL;
    unsigned char pv[32] __attribute__((aligned(16)));
    long k;
    int i;

    for (k = 0; k < ITER; k++) {
        F24(STEP_F)
        V12(STEP_V)
        p0 = vec_perm(p0, vec_ld(o, (unsigned char *)buf), ctl);
        p1 = vec_perm(p1, vec_ld(o + 2048, (unsigned char *)buf), ctl);
        o = (o + 16) & 2047;
        x0 ^= x0 << 13; x0 ^= x0 >> 17; x0 ^= x0 << 5;
        acc += buf[x0 & 1023] ^ buf[(x0 >> 10) & 1023];
    }
    *stuck = 0;
    F24(FOLD_F)
    V12(SAVE_V)
    for (i = 0; i < 12 * 4; i++) {
        uint32_t b;
        float v = vout[i / 4][i % 4];

        memcpy(&b, &v, 4);
        FOLD(b)
        if (v == -2.0f || !isfinite(v))
            (*stuck)++;
    }
    vec_st(p0, 0, pv);
    vec_st(p1, 16, pv);
    for (i = 0; i < 32; i++)
        FOLD(pv[i])
    FOLD(x0) FOLD(acc)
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
    int i, stuck;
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
    for (i = 0; i < 1024; i++) {
        x = x * 1664525u + 1013904223u;
        buf[i] = x;
    }
    for (i = 0; i < 16; i++)
        perm[i] = (unsigned char)((i * 7 + 3) & 31);
    while (now() < end) {
        t = now();
        h = pass(&stuck);
        gf = (double)ITER * FLOPS_PER_BODY / (now() - t) / 1e9;
        if (!passes) {
            ref = h;
            snprintf(line, sizeof line, "reference %016llx, stuck chains %d of 72",
                     (unsigned long long)ref, stuck);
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
