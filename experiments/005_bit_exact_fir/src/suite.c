#include "backend.h"
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

static fir_context context;
static union { float f32[MAX_BLOCK]; int16_t q15[MAX_BLOCK]; } input;
static union { float f32[EXP005_MAX_SAMPLES]; int16_t q15[EXP005_MAX_SAMPLES]; } output;

static uint32_t fnv1a(uint32_t hash, uint32_t value, unsigned bytes)
{
    while (bytes--) {
        hash = (hash ^ (value & 0xffu)) * 16777619u;
        value >>= 8;
    }
    return hash;
}

static uint32_t float_bits(float value)
{
    uint32_t bits;
    memcpy(&bits, &value, sizeof(bits));
    return bits;
}

/* gamma_M * sum|h*x|, see numeric_contract.md. */
static double float_bound(const fir_fixture *f, size_t n)
{
    const double mu = (double)f->taps / 16777216.0;
    double magnitude = 0.0;
    for (size_t k = 0; k < f->taps && k <= n; ++k) {
        magnitude += fabs((double)f->h[k] * f->x[n - k]);
    }
    return mu / (1.0 - mu) * magnitude / 1073741824.0;
}

/* Everything needed to recompute the first wrong output by hand. */
static void explain(const fir_backend *b, const fir_fixture *f, size_t block, size_t n)
{
    const int expected = (b->is_floor ? f->floor : f->half_away)[n];
    const long acc_high = (long)(f->acc[n] / 1000000000), acc_low = (long)(f->acc[n] % 1000000000);
    printf("{\"type\":\"mismatch\",\"implementation\":\"%s\",\"case\":\"%s\",\"block\":%u,"
           "\"sample\":%u,\"acc_e9\":[%ld,%ld],\"expected\":%d,",
           b->name, f->name, (unsigned)block, (unsigned)n, acc_high, acc_low, expected);
    if (b->is_float) {
        printf("\"actual_hex\":\"%08" PRIx32 "\",", float_bits(output.f32[n]));
    } else {
        const int actual = output.q15[n];
        printf("\"actual\":%d,\"error_lsb\":%d,", actual,
               actual > expected ? actual - expected : expected - actual);
    }
    printf("\"taps\":[");
    for (size_t k = 0; k < f->taps; ++k) printf("%s%d", k ? "," : "", f->h[k]);
    printf("],\"window\":[");
    for (size_t k = 0; k < f->taps; ++k) printf("%s%d", k ? "," : "", k <= n ? f->x[n - k] : 0);
    puts("]}");
}

static void stream(const fir_backend *b, const fir_fixture *f, size_t block)
{
    for (size_t offset = 0; offset < f->count; offset += block) {
        const size_t left = f->count - offset, count = left < block ? left : block;
        if (b->is_float) {
            for (size_t i = 0; i < count; ++i) input.f32[i] = (float)f->x[offset + i] / 32768.0f;
            b->process(&context, input.f32, output.f32 + offset, count);
        } else {
            memcpy(input.q15, f->x + offset, count * sizeof(int16_t));
            b->process(&context, input.q15, output.q15 + offset, count);
        }
    }
}

static size_t compare(const fir_backend *b, const fir_fixture *f, size_t block, uint32_t *hash)
{
    size_t mismatches = 0;
    *hash = 2166136261u;
    for (size_t n = 0; n < f->count; ++n) {
        bool ok;
        if (b->is_float) {
            const double reference = (double)f->acc[n] / 1073741824.0;
            /* The negated form also rejects NaN. */
            ok = fabs(output.f32[n] - reference) <= float_bound(f, n);
            *hash = fnv1a(*hash, float_bits(output.f32[n]), 4);
        } else {
            ok = output.q15[n] == (b->is_floor ? f->floor : f->half_away)[n];
            *hash = fnv1a(*hash, (uint16_t)output.q15[n], 2);
        }
        if (!ok && mismatches++ == 0) explain(b, f, block, n);
    }
    return mismatches;
}

static size_t check_backend(const fir_backend *b, bool *ok)
{
    static const size_t blocks[] = {1, 2, 3, 5, 7, 16, 31, 32, 64, 128, 256};
    size_t total = 0;
    for (size_t c = 0; c < fixture_count; ++c) {
        const fir_fixture *f = &fixtures[c];
        for (size_t i = 0; i < sizeof(blocks) / sizeof(blocks[0]); ++i) {
            size_t mismatches = 0;
            uint32_t hash[2] = {0, 0};
            bool init = true;
            for (int pass = 0; pass < 2; ++pass) {
                /* The first stream leaves history; init must clear all of it. */
                memset(&context.state, 0x55, sizeof(context.state));
                init = context_init(&context, b, f->h, f->taps) && init;
                memset(&output, 0xa5, sizeof(output));
                stream(b, f, blocks[i]);
                mismatches += compare(b, f, blocks[i], &hash[pass]);
            }
            const bool guards = context_intact(&context);
            *ok = *ok && init && guards && hash[0] == hash[1];
            total += mismatches;
            printf("{\"type\":\"check\",\"implementation\":\"%s\",\"case\":\"%s\",\"block\":%u,"
                   "\"mismatches\":%u,\"init\":%s,\"guards\":%s,\"fnv1a\":[\"%08" PRIx32 "\",\"%08" PRIx32 "\"]",
                   b->name, f->name, (unsigned)blocks[i], (unsigned)mismatches,
                   init ? "true" : "false", guards ? "true" : "false", hash[0], hash[1]);
            /* One partition carries the float words so the PC can apply the
             * bound itself. Hashes tie the other partitions to these words. */
            if (b->is_float && blocks[i] == 64) {
                printf(",\"output_hex\":\"");
                for (size_t n = 0; n < f->count; ++n) printf("%08" PRIx32, float_bits(output.f32[n]));
                putchar('"');
            }
            puts("}");
        }
    }
    return total;
}

/* Init with an unpadded odd length: record the status and the resulting error. */
static void probe_cmsis_odd_length(void)
{
    const fir_fixture *f = NULL;
    for (size_t c = 0; c < fixture_count; ++c) {
        if (!strcmp(fixtures[c].name, "random_lowpass")) f = &fixtures[c];
    }
    if (!f) return;
    memset(&context, 0, sizeof(context));
    for (size_t k = 0; k < f->taps; ++k) context.taps.q15[k] = f->h[f->taps - 1 - k];
    const int status = arm_fir_init_q15(&context.filter.cmsis_q15, (uint16_t)f->taps,
                                        context.taps.q15, context.state.q15, MAX_BLOCK);
    size_t wrong = 0, without_newest = 0;
    if (status == ARM_MATH_SUCCESS) {
        for (size_t n = 0; n < f->count; ++n) {
            arm_fir_q15(&context.filter.cmsis_q15, f->x + n, output.q15, 1);
            const int64_t rest = f->acc[n] - (int64_t)f->h[0] * f->x[n];
            const int64_t floored = rest >= 0 ? rest / 32768 : -((-rest + 32767) / 32768);
            wrong += output.q15[0] != f->floor[n];
            without_newest += output.q15[0] == floored;
        }
    }
    printf("{\"type\":\"cmsis_odd_taps\",\"taps\":%u,\"status\":%d,\"samples\":%u,"
           "\"mismatches\":%u,\"equal_without_h0\":%u}\n", (unsigned)f->taps, status,
           (unsigned)f->count, (unsigned)wrong, (unsigned)without_newest);
}

/* Two (-32768)^2 products sum to 2^31, which needs a 64-bit addition. Volatile
 * operands prevent constant folding. The generic C version has undefined
 * behavior here, so sanitizer builds skip it. */
static void probe_smlald(void)
{
#ifndef EXP005_SANITIZE
    volatile uint32_t operand = 0x80008000u;
    const uint64_t sum = (uint64_t)__SMLALD(operand, operand, 0);
    printf("{\"type\":\"cmsis_smlald\",\"high\":%" PRIu32 ",\"low\":%" PRIu32 "}\n",
           (uint32_t)(sum >> 32), (uint32_t)sum);
#endif
}

bool run_checks(void)
{
    bool ok = true;
    for (size_t b = 0; b < backend_count; ++b) {
        ok = check_backend(&backends[b], &ok) == 0 && ok;
    }
    probe_cmsis_odd_length();
    probe_smlald();
    fflush(stdout);
    return ok;
}

bool run_negative_control(void)
{
    bool ok = true;
    return check_backend(&half_up_control, &ok) != 0 && ok;
}
