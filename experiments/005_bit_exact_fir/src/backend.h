#ifndef EXP005_BACKEND_H
#define EXP005_BACKEND_H

#include "fir_f32.h"
#include "fir_q15.h"
#include "fixtures.h"
#include "dsp/filtering_functions.h"
#include <stdbool.h>

/* CMSIS Q15 needs an even tap count and taps + block state samples. */
enum { MAX_BLOCK = 256, PADDED_TAPS = EXP005_MAX_TAPS + 1, STATE = PADDED_TAPS + MAX_BLOCK };

typedef struct {
    uint32_t before;
    union { float f32[STATE]; int16_t q15[STATE]; } state;
    uint32_t after;
    union { float f32[PADDED_TAPS]; int16_t q15[PADDED_TAPS]; } taps;
    union {
        fir_f32 f32;
        fir_q15 q15;
        arm_fir_instance_f32 cmsis_f32;
        arm_fir_instance_q15 cmsis_q15;
    } filter;
} fir_context;

typedef struct {
    const char *name;
    bool is_float;
    bool is_floor; /* compare with the floor profile instead of half_away */
    bool (*init)(fir_context *, const int16_t *h, size_t taps);
    void (*process)(fir_context *, const void *in, void *out, size_t count);
} fir_backend;

extern const fir_backend backends[];
extern const size_t backend_count;
extern const fir_backend half_up_control;

bool context_init(fir_context *context, const fir_backend *backend, const int16_t *h, size_t taps);
bool context_intact(const fir_context *context);
bool run_checks(void);
bool run_negative_control(void);
bool run_benchmarks(void); /* target only */

#endif
