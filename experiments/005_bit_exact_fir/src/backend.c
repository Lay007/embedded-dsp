#include "backend.h"
#include "fir_q15_dual.h"
#include <string.h>

static const uint32_t GUARD = 0x1234abcd;

static void to_float(float *out, const int16_t *in, size_t count)
{
    for (size_t i = 0; i < count; ++i) out[i] = (float)in[i] / 32768.0f;
}

static bool c_f32_init(fir_context *c, const int16_t *h, size_t taps)
{
    to_float(c->taps.f32, h, taps);
    return fir_f32_init(&c->filter.f32, c->taps.f32, taps, c->state.f32, MAX_BLOCK);
}

static void c_f32(fir_context *c, const void *in, void *out, size_t count)
{
    (void)fir_f32_process(&c->filter.f32, in, out, count);
}

static bool cmsis_f32_init(fir_context *c, const int16_t *h, size_t taps)
{
    for (size_t k = 0; k < taps; ++k) c->taps.f32[k] = (float)h[taps - 1 - k] / 32768.0f;
    arm_fir_init_f32(&c->filter.cmsis_f32, (uint16_t)taps, c->taps.f32, c->state.f32, MAX_BLOCK);
    return true;
}

static void cmsis_f32(fir_context *c, const void *in, void *out, size_t count)
{
    arm_fir_f32(&c->filter.cmsis_f32, in, out, (uint32_t)count);
}

static bool c_q15_init(fir_context *c, const int16_t *h, size_t taps)
{
    memcpy(c->taps.q15, h, taps * sizeof(*h));
    return fir_q15_init(&c->filter.q15, c->taps.q15, taps, c->state.q15, MAX_BLOCK);
}

static void c_q15(fir_context *c, const void *in, void *out, size_t count)
{
    (void)fir_q15_process(&c->filter.q15, in, out, count);
}

static void dual_q15(fir_context *c, const void *in, void *out, size_t count)
{
    (void)fir_q15_process_dual(&c->filter.q15, in, out, count);
}

static bool cmsis_q15_init(fir_context *c, const int16_t *h, size_t taps)
{
    /* At least four and an even number of taps. Leading zeros in the reversed
     * array belong to the oldest samples and do not change the sum. */
    size_t padded = taps + (taps & 1u);
    if (padded < 4) padded = 4;
    memset(c->taps.q15, 0, (padded - taps) * sizeof(*h));
    for (size_t k = 0; k < taps; ++k) c->taps.q15[padded - 1 - k] = h[k];
    return arm_fir_init_q15(&c->filter.cmsis_q15, (uint16_t)padded, c->taps.q15,
                            c->state.q15, MAX_BLOCK) == ARM_MATH_SUCCESS;
}

static void cmsis_q15(fir_context *c, const void *in, void *out, size_t count)
{
    arm_fir_q15(&c->filter.cmsis_q15, in, out, (uint32_t)count);
}

/* Reuses the portable filter's state handling with a different rounding rule.
 * The comparison must reject it wherever the two contracts differ. */
static void half_up_q15(fir_context *c, const void *in, void *out, size_t count)
{
    fir_q15 *f = &c->filter.q15;
    int16_t *y = out;
    memcpy(f->state + f->taps - 1, in, count * sizeof(int16_t));
    for (size_t n = 0; n < count; ++n) {
        int64_t sum = 16384;
        for (size_t k = 0; k < f->taps; ++k) {
            sum += (int64_t)f->coefficients[k] * f->state[f->taps - 1 + n - k];
        }
        const int64_t rounded = sum >= 0 ? sum / 32768 : -((-sum + 32767) / 32768);
        y[n] = rounded > INT16_MAX ? INT16_MAX : rounded < INT16_MIN ? INT16_MIN : (int16_t)rounded;
    }
    memmove(f->state, f->state + count, (f->taps - 1) * sizeof(int16_t));
}

const fir_backend backends[] = {
    {"c_f32", true, false, c_f32_init, c_f32},
    {"cmsis_f32", true, false, cmsis_f32_init, cmsis_f32},
    {"c_q15", false, false, c_q15_init, c_q15},
    {"dual_q15", false, false, c_q15_init, dual_q15},
    {"cmsis_q15", false, true, cmsis_q15_init, cmsis_q15},
};
const size_t backend_count = sizeof(backends) / sizeof(backends[0]);
const fir_backend half_up_control = {"half_up_control", false, false, c_q15_init, half_up_q15};

bool context_init(fir_context *context, const fir_backend *backend, const int16_t *h, size_t taps)
{
    context->before = context->after = GUARD;
    return backend->init(context, h, taps);
}

bool context_intact(const fir_context *context)
{
    return context->before == GUARD && context->after == GUARD;
}
