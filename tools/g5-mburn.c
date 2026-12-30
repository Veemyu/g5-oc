/* g5-mburn: self-checking RAM, processor-bus and L2 test for a Power Mac G5 (Tiger).
 *
 *     g5-mburn ID SECONDS MB
 *
 * Fills MB megabytes with a pattern that depends on each 16-byte block's address
 * and the pass, then per pass:
 *   A  write the pattern P, sequentially
 *   B  read and check P, write its complement ~P (moving inversion)
 *   C  read and check ~P at random 128-byte lines (defeats prefetching: every
 *      access is a DRAM row miss and an L2 eviction)
 *   D  read and check ~P, sequentially
 * The buffer is far larger than the 512 KB L2, so every line goes over the processor
 * bus and through the U3 to the DIMMs and back. All loads and stores are AltiVec
 * (16 bytes). The pattern changes every pass, so stuck or coupled bits show up.
 * Files:
 *   /tmp/oc-mburn-ID.count  "passes errors GB/s" (rewritten per pass)
 *   /tmp/oc-mburn-ID.log    start line, the first 20 MISMATCH lines, done
 * Build: gcc -std=gnu99 -O2 -mcpu=970 -faltivec */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

typedef vector unsigned int vu;

static unsigned int lanes4[4] __attribute__((aligned(16))) = {0, 1, 2, 3};
static unsigned int kadd4[4] __attribute__((aligned(16))) =
    {0x9e3779b9u, 0x7f4a7c15u, 0x85ebca6bu, 0xc2b2ae35u};
static char logname[64];
static long errors;
static int logged;

/* One xorshift round per 32-bit lane; 17 is splatted as -15 (shifts use 5 bits). */
#define MIX(x) (x = vec_xor(x, vec_sl(x, s13)), x = vec_xor(x, vec_sr(x, s17)), \
                x = vec_xor(x, vec_sl(x, s5)))
#define PAT(e, idx) (e = vec_xor(idx, seed), MIX(e), e = vec_add(e, kadd), MIX(e))

static double now(void)
{
    struct timeval tv;

    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}

static void note(const char *text)
{
    FILE *f = fopen(logname, "a");
    time_t t = time(NULL);
    char stamp[16];

    if (!f)
        return;
    strftime(stamp, sizeof stamp, "%H:%M:%S", localtime(&t));
    fprintf(f, "%s %s\n", stamp, text);
    fclose(f);
}

static void report(char phase, long pass, size_t offset, vu want, vu got)
{
    unsigned int w[4] __attribute__((aligned(16))), g[4] __attribute__((aligned(16)));
    char line[200];

    errors++;
    if (logged >= 20)
        return;
    logged++;
    vec_st(want, 0, w);
    vec_st(got, 0, g);
    snprintf(line, sizeof line,
             "MISMATCH pass %ld phase %c offset 0x%08lx: expected %08x %08x %08x %08x, "
             "read %08x %08x %08x %08x", pass, phase, (unsigned long)offset,
             w[0], w[1], w[2], w[3], g[0], g[1], g[2], g[3]);
    note(line);
}

/* mode 'A' write P, 'B' check P and write ~P, 'D' check ~P; all sequential. */
static void sweep(vu *buf, size_t blocks, const unsigned int *seed4, char mode, long pass)
{
    vu s13 = vec_splat_u32(13), s17 = vec_splat_u32(-15), s5 = vec_splat_u32(5);
    vu four = vec_splat_u32(4), seed = vec_ld(0, seed4), kadd = vec_ld(0, kadd4);
    vu idx = vec_ld(0, lanes4), e, a;
    size_t i;

    for (i = 0; i < blocks; i++, idx = vec_add(idx, four)) {
        PAT(e, idx);
        if (mode == 'A') {
            buf[i] = e;
            continue;
        }
        a = buf[i];
        if (mode == 'D')
            e = vec_nor(e, e);
        if (vec_any_ne(a, e))
            report(mode, pass, i * 16, e, a);
        if (mode == 'B')
            buf[i] = vec_nor(e, e);
    }
}

/* Phase C: check ~P at random 128-byte lines, as many lines as the buffer has. */
static void scatter(vu *buf, size_t blocks, const unsigned int *seed4, long pass, uint32_t r)
{
    vu s13 = vec_splat_u32(13), s17 = vec_splat_u32(-15), s5 = vec_splat_u32(5);
    vu four = vec_splat_u32(4), seed = vec_ld(0, seed4), kadd = vec_ld(0, kadd4);
    vu lanes = vec_ld(0, lanes4), idx, e, a;
    unsigned int base[4] __attribute__((aligned(16)));
    size_t lines = blocks / 8, n, line;
    int k;

    for (n = 0; n < lines; n++) {
        r ^= r << 13; r ^= r >> 17; r ^= r << 5;
        line = r % lines;
        base[0] = (unsigned int)(line * 8 * 4);
        idx = vec_add(vec_splat(vec_ld(0, base), 0), lanes);
        for (k = 0; k < 8; k++, idx = vec_add(idx, four)) {
            PAT(e, idx);
            e = vec_nor(e, e);
            a = buf[line * 8 + k];
            if (vec_any_ne(a, e))
                report('C', pass, (line * 8 + k) * 16, e, a);
        }
    }
}

int main(int argc, char **argv)
{
    unsigned int seed4[4] __attribute__((aligned(16)));
    char countname[64], line[160];
    double end, t, gbs = 0;
    size_t bytes, blocks;
    uint32_t x;
    long passes = 0;
    vu *buf;
    FILE *f;
    int i;

    if (argc < 4) {
        fprintf(stderr, "usage: %s ID SECONDS MB\n", argv[0]);
        return 2;
    }
    end = now() + atof(argv[2]);
    bytes = (size_t)atol(argv[3]) << 20;
    blocks = bytes / 16;
    snprintf(logname, sizeof logname, "/tmp/oc-mburn-%s.log", argv[1]);
    snprintf(countname, sizeof countname, "/tmp/oc-mburn-%s.count", argv[1]);
    buf = valloc(bytes);
    if (!buf || blocks < 8) {
        note("cannot allocate the buffer");
        return 1;
    }
    snprintf(line, sizeof line, "start: %lu MB at %p", (unsigned long)(bytes >> 20), (void *)buf);
    note(line);
    x = 2463534242u ^ (uint32_t)atoi(argv[1]) * 2654435761u;
    while (now() < end) {
        for (i = 0; i < 4; i++) {
            x = x * 1664525u + 1013904223u;
            seed4[i] = x;
        }
        t = now();
        sweep(buf, blocks, seed4, 'A', passes + 1);
        sweep(buf, blocks, seed4, 'B', passes + 1);
        scatter(buf, blocks, seed4, passes + 1, x | 1);
        sweep(buf, blocks, seed4, 'D', passes + 1);
        gbs = 5.0 * bytes / (now() - t) / 1e9;
        passes++;
        if ((f = fopen(countname, "w"))) {
            fprintf(f, "%ld %ld %.2f\n", passes, errors, gbs);
            fclose(f);
        }
    }
    snprintf(line, sizeof line, "done: %ld passes, %ld errors", passes, errors);
    note(line);
    return 0;
}
