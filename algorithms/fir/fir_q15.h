#ifndef EMBEDDED_DSP_FIR_Q15_H
#define EMBEDDED_DSP_FIR_Q15_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    const int16_t *coefficients;
    int16_t *state;
    size_t taps;
    size_t max_block;
} fir_q15;

/* Coefficients are b[0]..b[taps-1]; b[0] multiplies the current sample.
 * State has taps + max_block - 1 samples. Input/output/state must not overlap.
 * The caller owns all buffers. Init clears history; process preserves it.
 * Invalid arguments return false without changing state or output.
 * Signed Q1.15 with up to 65536 taps. Round once to nearest (ties away
 * from zero), then saturate to int16. Feed taps - 1 zeros for the tail. */
bool fir_q15_init(fir_q15 *filter, const int16_t *coefficients, size_t taps,
                  int16_t *state, size_t max_block);
bool fir_q15_process(fir_q15 *filter, const int16_t *input, int16_t *output, size_t count);

#endif
