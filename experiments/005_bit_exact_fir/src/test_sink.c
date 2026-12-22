/* The benchmark hash must see every output byte the kernels stored. */
#include "sink.h"
#include <stdio.h>
#include <string.h>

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
static int change_seen(int16_t *y, const void *data, int16_t value)
{
    const uint32_t before = sink_fold(SINK_START, 0, data, sizeof(uint32_t));
    y[0] = value;
    return before != sink_fold(SINK_START, 0, data, sizeof(uint32_t));
}

static int change_seen_f32(float *y, const void *data, float value)
{
    const uint32_t before = sink_fold(SINK_START, 0, data, sizeof(uint32_t));
    y[0] = value;
    return before != sink_fold(SINK_START, 0, data, sizeof(uint32_t));
}

/* Repeat one block as the benchmark does; optionally damage a single call. */
static uint32_t series(const void *block, size_t bytes, uint32_t calls, uint32_t damaged)
{
    unsigned char copy[1024];
    uint32_t hash = SINK_START;
    memcpy(copy, block, bytes);
    for (uint32_t r = 0; r < calls; ++r) {
        copy[bytes - 1] ^= r == damaged;
        hash = sink_fold(hash, r, copy, bytes);
        copy[bytes - 1] ^= r == damaged;
    }
    return hash;
}

int main(void)
{
    /* Published FNV-1a value of "foobar"; the call number takes the first four bytes. */
    check(sink_fold(SINK_START, 0x626f6f66u, "ar", 2) == 0xbf9cf968u, "FNV-1a test value");

    /* Volatile pointers hide that both arguments name the same buffer. */
    int (*volatile q15)(int16_t *, const void *, int16_t) = change_seen;
    int (*volatile f32)(float *, const void *, float) = change_seen_f32;
    output.q15[0] = 1;
    check(q15(output.q15, &output, 5), "stale Q15 output");
    output.f32[0] = 1.0f;
    check(f32(output.f32, &output, 2.0f), "stale float output");

    unsigned char bytes[40];
    for (size_t offset = 0; offset < 4; ++offset) {
        for (size_t count = 1; count <= 33; ++count) {
            memset(bytes, 0x5a, sizeof(bytes));
            const uint32_t before = sink_fold(SINK_START, 1, bytes + offset, count);
            for (size_t i = 0; i < count; ++i) {
                bytes[offset + i] ^= 0x80;
                check(sink_fold(SINK_START, 1, bytes + offset, count) != before, "ignored byte");
                bytes[offset + i] ^= 0x80;
            }
            bytes[offset + count] ^= 0x80;
            check(sink_fold(SINK_START, 1, bytes + offset, count) == before, "read past the end");
            memset(bytes, 0x5a, sizeof(bytes));
            sink_invert(bytes + offset, count);
            for (size_t i = 0; i < sizeof(bytes); ++i) {
                check(bytes[i] == (i >= offset && i < offset + count ? 0xa5 : 0x5a), "inverted range");
            }
        }
    }

    /* D6: every block size in bytes used by the benchmark, 1008 equal blocks.
     * The old checksum ignored all calls after the warm-up. */
    unsigned char block[1024];
    for (size_t i = 0; i < sizeof(block); ++i) block[i] = (unsigned char)(i * 37 + 11);
    static const unsigned char zeros[1024];
    for (size_t size = 32; size <= sizeof(block); size *= 2) {
        const uint32_t good = series(block, size, 1008, UINT32_MAX);
        uint32_t stopped = series(block, size, 8, UINT32_MAX);
        for (uint32_t r = 8; r < 1008; ++r) stopped = sink_fold(stopped, r, zeros, size);
        check(stopped != good, "1000 zero blocks after the warm-up");
        check(series(block, size, 1007, UINT32_MAX) != good, "missing call");
        check(series(block, size, 1009, UINT32_MAX) != good, "extra call");
        for (uint32_t r = 0; r < 1008; ++r) check(series(block, size, 1008, r) != good, "one bit of one call");
    }
    puts(failures ? "sink FAIL" : "sink PASS");
    return failures != 0;
}
