#include "backend.h"
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

static fir_backend backend;
static float output[EXP001_MAX_SAMPLES];

bool run_api_checks(void)
{
    const float coefficients[] = {1.0f};
    float state[2] = {9.0f, 9.0f}, result = 7.0f, sample = 0.25f;
    fir_f32 filter = {0};
    bool ok = !fir_f32_init(NULL, coefficients, 1, state, 1) &&
        !fir_f32_init(&filter, coefficients, 0, state, 1) &&
        !fir_f32_init(&filter, coefficients, 1, state, 0) &&
        !fir_f32_init(&filter, NULL, 1, state, 1) &&
        !fir_f32_init(&filter, coefficients, 1, NULL, 1) &&
        !fir_f32_init(&filter, coefficients, SIZE_MAX, state, 1) &&
        !fir_f32_process(&filter, &sample, &result, 1) && state[0] == 9.0f;
    ok = fir_f32_init(&filter, coefficients, 1, state, 1) && ok;
    ok = !fir_f32_process(&filter, &sample, &result, 2) && result == 7.0f && ok;
    ok = fir_f32_process(&filter, NULL, NULL, 0) && ok;
    ok = fir_f32_process(&filter, &sample, &result, 1) && result == sample && ok;
    ok = fir_f32_init(&filter, coefficients, 1, state, 1) && state[0] == 0.0f && ok;
    printf("{\"type\":\"api\",\"pass\":%s}\n", ok ? "true" : "false");
    return ok;
}

bool run_suite(void)
{
    const size_t blocks[] = {1, 16, 64, 128, 0};
    const size_t mixed[] = {1, 7, 31, 2, 64, 3, 128};
    const fir_process processes[] = {portable_process, cmsis_process};
    const char *names[] = {"c", "cmsis"};
    bool all_ok = true;
    for (size_t impl = 0; impl < 2; ++impl) {
        for (size_t c = 0; c < EXP001_CASES; ++c) {
            const fir_fixture *fixture = &fixtures[c];
            for (size_t b = 0; b < sizeof(blocks) / sizeof(blocks[0]); ++b) {
                // Every schedule starts with zero history, including after another case.
                backend_init(&backend, fixture);
                size_t offset = 0, step = 0;
                while (offset < fixture->count) {
                    size_t count = blocks[b] ? blocks[b] : mixed[step++ % 7];
                    if (count > fixture->count - offset) {
                        count = fixture->count - offset;
                    }
                    processes[impl](&backend, fixture->input + offset, output + offset, count);
                    offset += count;
                }
                size_t failures = 0;
                for (size_t n = 0; n < fixture->count; ++n) {
                    const double expected = fixture->reference[n];
                    if (!isfinite(output[n]) || fabs(output[n] - expected) >
                        EXP001_ATOL + EXP001_RTOL * fabs(expected)) {
                        ++failures;
                    }
                }
                const bool guards = backend.before == 0x1234abcd && backend.after == 0x1234abcd;
                all_ok = all_ok && failures == 0 && guards;
                printf("{\"type\":\"check\",\"implementation\":\"%s\",\"case\":\"%s\","
                       "\"block\":%u,\"failures\":%u,\"guards\":%s,\"output_hex\":[",
                       names[impl], fixture->name, (unsigned)blocks[b], (unsigned)failures,
                       guards ? "true" : "false");
                for (size_t n = 0; n < fixture->count; ++n) {
                    printf("%s\"%08" PRIx32 "\"", n ? "," : "", sample_bits(output[n]));
                }
                puts("]}");
            }
        }
    }
    return all_ok;
}
