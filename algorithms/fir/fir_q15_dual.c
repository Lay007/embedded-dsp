#include "fir_q15_dual.h"
#include <string.h>

#if defined(__ARM_FEATURE_SIMD32) && __ARM_FEATURE_SIMD32
#include <arm_acle.h>

static inline int64_t mac_pair(int64_t sum, const int16_t *h, const int16_t *newest)
{
    int16x2_t coefficients, samples;
    /* memcpy permits any halfword alignment; it compiles to one LDR on M7. */
    memcpy(&coefficients, h, sizeof(coefficients));
    memcpy(&samples, newest - 1, sizeof(samples));
    /* h[0]*x[n] + h[1]*x[n-1]: the crossed form avoids reversing the taps. */
    return __smlaldx(coefficients, samples, sum);
}
#else
static inline int64_t mac_pair(int64_t sum, const int16_t *h, const int16_t *newest)
{
    return sum + (int64_t)h[0] * newest[0] + (int64_t)h[1] * newest[-1];
}
#endif

static inline int16_t requantize(int64_t sum)
{
    /* Division truncates toward zero, so a signed half gives ties away from
     * zero without shifting a negative integer. */
    const int64_t rounded = (sum + (sum < 0 ? -16384 : 16384)) / 32768;
    return rounded > INT16_MAX ? INT16_MAX :
           rounded < INT16_MIN ? INT16_MIN : (int16_t)rounded;
}

bool fir_q15_process_dual(fir_q15 *filter, const int16_t *input, int16_t *output, size_t count)
{
    if (!filter || !filter->state || !filter->coefficients || !filter->taps ||
        count > filter->max_block || (count && (!input || !output))) {
        return false;
    }
    if (!count) {
        return true;
    }
    const size_t taps = filter->taps, history = taps - 1;
    memcpy(filter->state + history, input, count * sizeof(int16_t));
    for (size_t n = 0; n < count; ++n) {
        const int16_t *h = filter->coefficients;
        const int16_t *newest = filter->state + history + n;
        int64_t sum = 0;
        /* Index from the newest sample. Stepping the pointer itself would form
         * an address before the state array on the last iteration. */
        size_t k = 0;
        for (; taps - k >= 4; k += 4) {
            sum = mac_pair(sum, h + k, newest - k);
            sum = mac_pair(sum, h + k + 2, newest - k - 2);
        }
        if ((taps - k) & 2u) {
            sum = mac_pair(sum, h + k, newest - k);
            k += 2;
        }
        if (k < taps) {
            sum += (int64_t)h[k] * *(newest - k);
        }
        output[n] = requantize(sum);
    }
    memmove(filter->state, filter->state + count, history * sizeof(int16_t));
    return true;
}
