#include "backend.h"
#include <string.h>

void backend_init(fir_backend *backend, const fir_fixture *fixture)
{
    backend->before = backend->after = 0x1234abcd;
    fir_f32_init(&backend->portable, fixture->coefficients, fixture->taps,
                 backend->state, EXP001_MAX_BLOCK);
    for (size_t k = 0; k < fixture->taps; ++k) {
        backend->reversed[k] = fixture->coefficients[fixture->taps - 1 - k];
    }
    arm_fir_init_f32(&backend->cmsis, (uint16_t)fixture->taps,
                     backend->reversed, backend->state, EXP001_MAX_BLOCK);
}

void portable_process(fir_backend *backend, const float *input, float *output, size_t count)
{
    (void)fir_f32_process(&backend->portable, input, output, count);
}

void cmsis_process(fir_backend *backend, const float *input, float *output, size_t count)
{
    arm_fir_f32(&backend->cmsis, input, output, (uint32_t)count);
}

void empty_process(fir_backend *backend, const float *input, float *output, size_t count)
{
    (void)backend;
    (void)input;
    (void)output;
    (void)count;
}

uint32_t sample_bits(float sample)
{
    uint32_t bits;
    memcpy(&bits, &sample, sizeof(bits));
    return bits;
}
