#ifndef EMBEDDED_DSP_FIR_F32_H
#define EMBEDDED_DSP_FIR_F32_H

#include <stdbool.h>
#include <stddef.h>

typedef struct {
    const float *coefficients;
    float *state;
    size_t taps;
    size_t max_block;
} fir_f32;

/* Coefficients are b[0]..b[taps-1]; b[0] multiplies the current sample.
 * State has taps + max_block - 1 floats. Input/output/state must not overlap.
 * The caller owns all buffers. Init clears history; process preserves it.
 * Invalid arguments return false without changing state or output.
 * Buffers must contain finite values; no saturation or clipping is applied. */
bool fir_f32_init(fir_f32 *filter, const float *coefficients, size_t taps,
                  float *state, size_t max_block);
bool fir_f32_process(fir_f32 *filter, const float *input, float *output, size_t count);

#endif
