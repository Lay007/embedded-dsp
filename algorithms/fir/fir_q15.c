#include "fir_q15.h"
#include <stdint.h>
#include <string.h>

bool fir_q15_init(fir_q15 *filter, const int16_t *coefficients, size_t taps,
                  int16_t *state, size_t max_block)
{
    if (!filter || !coefficients || !state || !taps || taps > 65536u || !max_block ||
        taps > SIZE_MAX / sizeof(int16_t) ||
        max_block - 1 > SIZE_MAX / sizeof(int16_t) - taps) {
        return false;
    }
    *filter = (fir_q15){coefficients, state, taps, max_block};
    memset(state, 0, (taps + max_block - 1) * sizeof(int16_t));
    return true;
}

bool fir_q15_process(fir_q15 *filter, const int16_t *input, int16_t *output, size_t count)
{
    if (!filter || !filter->state || !filter->coefficients || !filter->taps ||
        count > filter->max_block || (count && (!input || !output))) {
        return false;
    }
    if (!count) {
        return true;
    }
    const size_t history = filter->taps - 1;
    memcpy(filter->state + history, input, count * sizeof(int16_t));
    for (size_t n = 0; n < count; ++n) {
        /* 65536 products of magnitude at most 2^30 fit in int64_t. */
        int64_t sum = 0;
        for (size_t k = 0; k < filter->taps; ++k) {
            sum += (int64_t)filter->coefficients[k] * filter->state[history + n - k];
        }
        const int64_t rounded = sum < 0 ? -((-sum + 16384) / 32768)
                                        : (sum + 16384) / 32768;
        output[n] = rounded > INT16_MAX ? INT16_MAX :
                    rounded < INT16_MIN ? INT16_MIN : (int16_t)rounded;
    }
    memmove(filter->state, filter->state + count, history * sizeof(int16_t));
    return true;
}
