/* g5-vburn: self-checking FPU and AltiVec load for a Power Mac G5 (Tiger, vecLib).
 *
 *     g5-vburn ID SECONDS [N]
 *
 * Alternates DGEMM (double precision: the two scalar FPUs with fused multiply-add)
 * and SGEMM (single precision: AltiVec) on fixed N x N matrices. Every result is
 * hashed and must equal the first one bit for bit; a difference is a computation
 * or memory error. Files:
 *   /tmp/oc-vburn-ID.count  "dpasses spasses mismatches dgflops sgflops" (rewritten per pass)
 *   /tmp/oc-vburn-ID.log    reference hashes, then one MISMATCH line per error
 * Run single-threaded (VECLIB_MAXIMUM_THREADS=1), one process per CPU. */
#include <Accelerate/Accelerate.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/time.h>
#include <time.h>

static double now(void)
{
    struct timeval tv;

    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}

static uint32_t hash(const void *p, size_t bytes)
{
    const uint32_t *w = p;
    uint32_t h = 2166136261u;
    size_t i;

    for (i = 0; i < bytes / 4; i++)
        h = (h ^ w[i]) * 16777619u;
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
    char logname[64], countname[64], line[128];
    double end, t, dg = 0, sg = 0, *ad, *bd, *cd;
    float *as, *bs, *cs;
    long dp = 0, sp = 0, bad = 0;
    uint32_t x = 12345, h, refd = 0, refs = 0;
    size_t i, nn;
    int n;
    FILE *f;

    if (argc < 3) {
        fprintf(stderr, "usage: %s ID SECONDS [N]\n", argv[0]);
        return 2;
    }
    end = now() + atof(argv[2]);
    n = argc > 3 ? atoi(argv[3]) : 768;
    nn = (size_t)n * n;
    snprintf(logname, sizeof logname, "/tmp/oc-vburn-%s.log", argv[1]);
    snprintf(countname, sizeof countname, "/tmp/oc-vburn-%s.count", argv[1]);
    ad = malloc(nn * sizeof *ad); bd = malloc(nn * sizeof *bd); cd = malloc(nn * sizeof *cd);
    as = malloc(nn * sizeof *as); bs = malloc(nn * sizeof *bs); cs = malloc(nn * sizeof *cs);
    if (!ad || !bd || !cd || !as || !bs || !cs) {
        note(logname, "out of memory");
        return 1;
    }
    for (i = 0; i < nn; i++) {
        x = x * 1664525u + 1013904223u;
        ad[i] = (x >> 8) / 8388608.0 - 1.0;
        as[i] = (float)ad[i];
        x = x * 1664525u + 1013904223u;
        bd[i] = (x >> 8) / 8388608.0 - 1.0;
        bs[i] = (float)bd[i];
    }
    while (now() < end) {
        t = now();
        cblas_dgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, n, n, n, 1.0, ad, n, bd, n,
                    0.0, cd, n);
        dg = 2.0 * n * n * n / (now() - t) / 1e9;
        h = hash(cd, nn * sizeof *cd);
        if (!dp) {
            refd = h;
        } else if (h != refd) {
            bad++;
            snprintf(line, sizeof line, "MISMATCH dgemm pass %ld: %08lx, reference %08lx",
                     dp + 1, (unsigned long)h, (unsigned long)refd);
            note(logname, line);
        }
        dp++;

        t = now();
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, n, n, n, 1.0f, as, n, bs, n,
                    0.0f, cs, n);
        sg = 2.0 * n * n * n / (now() - t) / 1e9;
        h = hash(cs, nn * sizeof *cs);
        if (!sp) {
            refs = h;
            snprintf(line, sizeof line, "reference N %d: dgemm %08lx sgemm %08lx", n,
                     (unsigned long)refd, (unsigned long)refs);
            note(logname, line);
        } else if (h != refs) {
            bad++;
            snprintf(line, sizeof line, "MISMATCH sgemm pass %ld: %08lx, reference %08lx",
                     sp + 1, (unsigned long)h, (unsigned long)refs);
            note(logname, line);
        }
        sp++;

        if ((f = fopen(countname, "w"))) {
            fprintf(f, "%ld %ld %ld %.2f %.2f\n", dp, sp, bad, dg, sg);
            fclose(f);
        }
    }
    note(logname, "done");
    return 0;
}
