#include "fir_f32.h"
#include "fir_q15.h"
#include <stdio.h>

enum { MAX_TAPS = 64, MAX_COUNT = 256, MAX_BLOCK = 64 };

static int read_samples(int16_t *q, float *f, size_t count)
{
    for (size_t i = 0; i < count; ++i) {
        int value;
        if (scanf("%d", &value) != 1 || value < INT16_MIN || value > INT16_MAX) return 0;
        q[i] = (int16_t)value;
        f[i] = value / 32768.0f;
    }
    return 1;
}

int main(void)
{
    int16_t h[MAX_TAPS], x[MAX_COUNT], state[MAX_TAPS + MAX_BLOCK - 1], y[MAX_BLOCK];
    float hf[MAX_TAPS], xf[MAX_COUNT], sf[MAX_TAPS + MAX_BLOCK - 1], yf[MAX_BLOCK];
    size_t taps, count, block;
    if (scanf("%zu%zu%zu", &taps, &count, &block) != 3 || !taps || taps > MAX_TAPS ||
        !count || count > MAX_COUNT || !block || block > MAX_BLOCK) return 1;
    if (!read_samples(h, hf, taps) || !read_samples(x, xf, count)) return 1;

    fir_q15 q;
    fir_f32 f;
    if (fir_q15_init(&q, h, 65537, state, block) ||
        fir_q15_init(&q, h, taps, state, SIZE_MAX)) return 2;
    // Reuse the buffers to check that init clears history between streams.
    for (int pass = 0; pass < 2; ++pass) {
        if (!fir_q15_init(&q, h, taps, state, block) ||
            !fir_f32_init(&f, hf, taps, sf, block)) return 3;
        for (size_t offset = 0; offset < count; offset += block) {
            size_t n = count - offset;
            if (n > block) n = block;
            if (!fir_q15_process(&q, NULL, NULL, 0) ||
                fir_q15_process(&q, x, y, block + 1) ||
                !fir_q15_process(&q, x + offset, y, n) ||
                !fir_f32_process(&f, xf + offset, yf, n)) return 4;
            for (size_t i = 0; i < n; ++i) printf("%d %.9g\n", (int)y[i], yf[i]);
        }
        // Leave nonzero history before the next initialization.
        if (!fir_q15_process(&q, h, y, 1) || !fir_f32_process(&f, hf, yf, 1)) return 5;
    }
    return 0;
}
