#ifndef EMBEDDED_DSP_FIR_Q15_DUAL_H
#define EMBEDDED_DSP_FIR_Q15_DUAL_H

#include "fir_q15.h"

/* Same contract, state layout and argument checks as fir_q15_process, using
 * two 16x16 products per SMLALDX on cores with the Arm DSP extension. Other
 * compilers use an equivalent C expression, so host tests cover the same loop.
 * Initialize with fir_q15_init. Little-endian targets only. */
bool fir_q15_process_dual(fir_q15 *filter, const int16_t *input, int16_t *output, size_t count);

#endif
