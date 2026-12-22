/* Where to put the zero that makes an odd-length filter acceptable to
 * arm_fir_q15. The taps are asymmetric because a symmetric filter cannot
 * distinguish the two ends of the coefficient array. */
#include "dsp/filtering_functions.h"
#include <stdint.h>
#include <stdio.h>

enum { TAPS = 31, PADDED = TAPS + 1, SAMPLES = 256, BLOCK = 32 };

static int16_t random_q15(uint32_t *state)
{
    *state = *state * 1664525u + 1013904223u;
    return (int16_t)((int32_t)(*state >> 16) - 32768);
}

int main(void)
{
    static q15_t h[TAPS], x[SAMPLES], oldest_zero[PADDED], newest_zero[PADDED];
    static q15_t exact[SAMPLES], delayed[SAMPLES], state[PADDED + BLOCK];
    uint32_t seed = 1;
    for (int k = 0; k < TAPS; ++k) h[k] = (q15_t)(random_q15(&seed) / 4);
    for (int n = 0; n < SAMPLES; ++n) x[n] = random_q15(&seed);
    for (int k = 0; k < TAPS; ++k) {
        oldest_zero[1 + k] = h[TAPS - 1 - k];
        newest_zero[k] = h[TAPS - 1 - k];
    }

    arm_fir_instance_q15 filter;
    if (arm_fir_init_q15(&filter, PADDED, oldest_zero, state, BLOCK) != ARM_MATH_SUCCESS) return 1;
    for (int n = 0; n < SAMPLES; n += BLOCK) arm_fir_q15(&filter, x + n, exact + n, BLOCK);
    if (arm_fir_init_q15(&filter, PADDED, newest_zero, state, BLOCK) != ARM_MATH_SUCCESS) return 1;
    for (int n = 0; n < SAMPLES; n += BLOCK) arm_fir_q15(&filter, x + n, delayed + n, BLOCK);

    int wrong = 0, not_delayed = 0;
    for (int n = 0; n < SAMPLES; ++n) {
        int64_t acc = 0;
        for (int k = 0; k < TAPS && k <= n; ++k) acc += (int64_t)h[k] * x[n - k];
        int64_t y = acc >= 0 ? acc / 32768 : -((-acc + 32767) / 32768); /* floor */
        y = y > INT16_MAX ? INT16_MAX : y < INT16_MIN ? INT16_MIN : y;
        wrong += exact[n] != y;
        if (n + 1 < SAMPLES) not_delayed += delayed[n + 1] != y;
    }
    printf("zero for oldest sample: %d mismatches; zero for newest sample: %d mismatches "
           "after removing one sample of delay\n", wrong, not_delayed);
    return wrong != 0 || not_delayed != 0;
}
