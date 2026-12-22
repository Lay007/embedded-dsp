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

/* Read, store through the element type as a kernel does, read again. With a
 * uint32_t * read the compiler may reuse the first value: the two accesses are
 * then assumed not to overlap. */
static uint32_t change_seen(int16_t *y, const void *data, int16_t value)
{
    const uint32_t before = sink_fold(0, data, sizeof(uint32_t));
    y[0] = value;
    return before ^ sink_fold(0, data, sizeof(uint32_t));
}

static uint32_t change_seen_f32(float *y, const void *data, float value)
{
    const uint32_t before = sink_fold(0, data, sizeof(uint32_t));
    y[0] = value;
    return before ^ sink_fold(0, data, sizeof(uint32_t));
}

int main(void)
{
    /* Little-endian words 0x00020001, 0x00000003: rotate, then XOR. */
    for (int n = 0; n < 3; ++n) output.q15[n] = (int16_t)(n + 1);
    check(sink_fold(0, output.q15, 3 * sizeof(int16_t)) == ((0x00020001u << 1) ^ 3u), "odd Q15 count");

    /* Volatile pointers hide that both arguments name the same buffer. */
    uint32_t (*volatile q15)(int16_t *, const void *, int16_t) = change_seen;
    uint32_t (*volatile f32)(float *, const void *, float) = change_seen_f32;
    check(q15(output.q15, &output, 5) == (1u ^ 5u), "stale Q15 output");
    output.f32[0] = 1.0f;
    check(f32(output.f32, &output, 2.0f) == (0x3f800000u ^ 0x40000000u), "stale float output");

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
