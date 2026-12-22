/* The benchmark checksum must see every output byte the kernels stored. */
#include "sink.h"
#include <stdio.h>

static union { float f32[8]; int16_t q15[16]; } output;
static int failures;

static void check(int ok, const char *what)
{
    if (!ok) {
        ++failures;
        printf("FAIL: %s\n", what);
    }
}

/* Store through typed pointers, as the kernels do. */
static void store_q15(int16_t *y, size_t count, int first)
{
    for (size_t n = 0; n < count; ++n) y[n] = (int16_t)(first + (int)n);
}

static void store_f32(float *y, size_t count, float first)
{
    for (size_t n = 0; n < count; ++n) y[n] = first + (float)n;
}

int main(void)
{
    /* Little-endian words 0x00020001, 0x00000003: rotate, then XOR. */
    store_q15(output.q15, 3, 1);
    check(sink_fold(0, output.q15, 3 * sizeof(int16_t)) == ((0x00020001u << 1) ^ 3u), "odd Q15 count");

    /* Alternating stores expose a stale read under strict aliasing. */
    uint32_t previous = 0;
    for (int round = 1; round <= 4; ++round) {
        store_q15(output.q15, 16, 100 * round);
        const uint32_t q15 = sink_fold(0, &output, sizeof(output.q15));
        store_f32(output.f32, 8, (float)round);
        const uint32_t f32 = sink_fold(0, &output, sizeof(output.f32));
        check(q15 != previous && f32 != q15, "stale output");
        previous = f32;
    }

    unsigned char bytes[40];
    for (size_t offset = 0; offset < 4; ++offset) {
        for (size_t count = 1; count <= 33; ++count) {
            memset(bytes, 0x5a, sizeof(bytes));
            const uint32_t before = sink_fold(0, bytes + offset, count);
            for (size_t i = 0; i < count; ++i) {
                bytes[offset + i] ^= 0x80;
                check(sink_fold(0, bytes + offset, count) != before, "ignored byte");
                bytes[offset + i] ^= 0x80;
            }
            bytes[offset + count] ^= 0x80;
            check(sink_fold(0, bytes + offset, count) == before, "read past the end");
        }
    }
    check(sink_fold(sink_fold(0, bytes, 4), bytes, 4) != 0, "equal blocks cancel");
    puts(failures ? "sink FAIL" : "sink PASS");
    return failures != 0;
}
