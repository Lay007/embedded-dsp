#ifndef EXP001_BACKEND_H
#define EXP001_BACKEND_H
#include "fir_f32.h"
#include "fixtures.h"
#include "dsp/filtering_functions.h"
#include <stdint.h>

typedef struct {
    fir_f32 portable;
    arm_fir_instance_f32 cmsis;
    float reversed[EXP001_MAX_TAPS];
    uint32_t before;
    float state[EXP001_MAX_TAPS + EXP001_MAX_BLOCK - 1];
    uint32_t after;
} fir_backend;

void backend_init(fir_backend *backend, const fir_fixture *fixture);
void portable_process(fir_backend *backend, const float *input, float *output, size_t count);
void cmsis_process(fir_backend *backend, const float *input, float *output, size_t count);
void empty_process(fir_backend *backend, const float *input, float *output, size_t count);
typedef void (*fir_process)(fir_backend *, const float *, float *, size_t);
bool run_suite(void);
bool run_api_checks(void);
void run_benchmarks(void);
uint32_t sample_bits(float sample);
#endif
