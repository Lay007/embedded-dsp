#include "fir_f32.h"
#include <stdint.h>
#include <string.h>

bool fir_f32_init(fir_f32 *filter, const float *coefficients, size_t taps,
                  float *state, size_t max_block)
{
    if (!filter || !coefficients || !state || !taps || !max_block ||
        taps > SIZE_MAX / sizeof(float) ||
        max_block - 1 > SIZE_MAX / sizeof(float) - taps) {
        return false;
    }
    *filter = (fir_f32){coefficients, state, taps, max_block};
    memset(state, 0, (taps + max_block - 1) * sizeof(float));
    return true;
}

bool fir_f32_process(fir_f32 *filter, const float *input, float *output, size_t count)
{
    if (!filter || !filter->state || !filter->coefficients || !filter->taps ||
        count > filter->max_block || (count && (!input || !output))) {
        return false;
    }
    if (!count) {
        return true;
    }
    const size_t history = filter->taps - 1;
    memcpy(filter->state + history, input, count * sizeof(float));
    for (size_t n = 0; n < count; ++n) {
        float sum = 0.0f;
        for (size_t k = 0; k < filter->taps; ++k) {
            sum += filter->coefficients[k] * filter->state[history + n - k];
        }
        output[n] = sum;
    }
    memmove(filter->state, filter->state + count, history * sizeof(float));
    return true;
}
