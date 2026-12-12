#include "fir_f32.h"
#include <stdio.h>

int main(void)
{
    float h[64], x[256], state[64 + 5 - 1], y[5];
    size_t taps, count;
    if (scanf("%zu%zu", &taps, &count) != 2 || taps == 0 || taps > 64 ||
        count == 0 || count > 256) return 1;
    for (size_t i = 0; i < taps; ++i)
        if (scanf("%f", &h[i]) != 1) return 1;
    for (size_t i = 0; i < count; ++i)
        if (scanf("%f", &x[i]) != 1) return 1;

    const size_t blocks[] = {1, 2, 5};
    for (size_t b = 0; b < 3; ++b) {
        fir_f32 filter;
        if (!fir_f32_init(&filter, h, taps, state, blocks[b])) return 1;
        for (size_t offset = 0; offset < count; offset += blocks[b]) {
            size_t n = count - offset;
            if (n > blocks[b]) n = blocks[b];
            if (!fir_f32_process(&filter, x + offset, y, n)) return 1;
            for (size_t i = 0; i < n; ++i) printf("%.9g ", y[i]);
        }
        puts("");
    }
    return 0;
}
