#include "backend.h"
#include "board.h"
#include "cycle_counter.h"
#include "sink.h"
#include "stm32f7xx.h"
#include <inttypes.h>
#include <stdio.h>
#include <string.h>

enum { WARMUP = 8, REPETITIONS = 1000 };
static fir_context context;
static union { float f32[MAX_BLOCK]; int16_t q15[MAX_BLOCK]; } input, output;
static uint32_t cycles[REPETITIONS];

static void empty_process(fir_context *c, const void *in, void *out, size_t count)
{
    (void)c;
    (void)in;
    (void)out;
    (void)count;
}

/* Separate calls leave few live variables in the loop. The compiler then holds
 * them in registers, so the timed interval has no stack access of its own. */
static __attribute__((noinline)) void prepare_output(size_t bytes)
{
    sink_invert(&output, bytes);
}

static __attribute__((noinline)) uint32_t consume_output(uint32_t sink, size_t call, size_t bytes)
{
    return sink_fold(sink, (uint32_t)call, &output, bytes);
}

static __attribute__((noinline)) uint32_t measure(
    void (*process)(fir_context *, const void *, void *, size_t), size_t block, size_t bytes)
{
    uint32_t sink = SINK_START;
    for (size_t r = 0; r < WARMUP + REPETITIONS; ++r) {
        /* The input repeats, so a stale output would equal the correct one.
         * Outside the timed interval, like the hash below. */
        prepare_output(bytes);
        __DSB();
        __ISB();
        const uint32_t start = cycle_counter_read();
        process(&context, &input, &output, block);
        __DSB();
        __ISB();
        const uint32_t end = cycle_counter_read();
        if (r >= WARMUP) cycles[r - WARMUP] = cycle_counter_elapsed(start, end);
        /* The PC recomputes the reported value from the reference outputs. */
        sink = consume_output(sink, r, bytes);
    }
    return sink;
}

static void time_series(const char *data, const char *name, size_t taps, size_t block, bool is_float,
                        void (*process)(fir_context *, const void *, void *, size_t))
{
    memset(&output, 0, sizeof(output));
    memset(cycles, 0, sizeof(cycles)); /* the analyzer rejects a zero left by a missing call */
    const uint32_t sink = measure(process, block, block * (is_float ? sizeof(float) : sizeof(int16_t)));
    printf("{\"type\":\"timing\",\"data\":\"%s\",\"implementation\":\"%s\",\"taps\":%u,\"block\":%u,"
           "\"warmup\":%u,\"output_fnv1a\":\"%08" PRIx32 "\",\"cycles\":[",
           data, name, (unsigned)taps, (unsigned)block, WARMUP, sink);
    for (size_t r = 0; r < REPETITIONS; ++r) printf("%s%" PRIu32, r ? "," : "", cycles[r]);
    puts("]}");
}

static void time_backend(const fir_backend *b, const fir_fixture *f, size_t block, bool empty)
{
    for (size_t n = 0; n < block; ++n) {
        if (b->is_float) {
            input.f32[n] = (float)f->x[n] / 32768.0f;
        } else {
            input.q15[n] = f->x[n];
        }
    }
    (void)context_init(&context, b, f->h, f->taps);
    time_series("q15_taps", empty ? "empty" : b->name, f->taps, block, b->is_float,
                empty ? empty_process : b->process);
}

/* Experiment 001 coefficients and noise in this firmware. Comparing with the
 * original image separates the measurement setup from the coefficient change.
 * The original C kernel read its taps from Flash, all kernels here use RAM. */
static void time_exp001(const char *data, const fir_backend *b, const fir_fixture *f, size_t block,
                        bool empty, bool flash)
{
    memcpy(input.f32, exp001_noise, block * sizeof(float));
    (void)context_init(&context, b, f->h, EXP001_TAPS);
    /* These taps are symmetric, so both storage orders are the same. */
    memcpy(context.taps.f32, exp001_taps, sizeof(exp001_taps));
    if (flash) context.filter.f32.coefficients = exp001_taps;
    time_series(data, empty ? "empty" : b->name, EXP001_TAPS, block, true,
                empty ? empty_process : b->process);
}

bool run_benchmarks(void)
{
    static const size_t blocks[] = {16, 32, 64, 128, 256}, exp001_blocks[] = {16, 64, 128};
    const fir_backend *const c = &backends[0], *const cmsis = &backends[1]; /* both float32 */
    const fir_fixture *f = NULL;
    for (size_t n = 0; n < fixture_count; ++n) {
        if (!strcmp(fixtures[n].name, "random_lowpass")) f = &fixtures[n];
    }
    if (!f || f->taps != EXP001_TAPS || f->count < MAX_BLOCK) return false;
    for (size_t i = 0; i < sizeof(blocks) / sizeof(blocks[0]); ++i) {
        time_backend(&backends[0], f, blocks[i], true);
        for (size_t b = 0; b < backend_count; ++b) time_backend(&backends[b], f, blocks[i], false);
    }
    for (size_t i = 0; i < sizeof(exp001_blocks) / sizeof(exp001_blocks[0]); ++i) {
        time_exp001("exp001", c, f, exp001_blocks[i], true, false);
        time_exp001("exp001", c, f, exp001_blocks[i], false, true);
        time_exp001("exp001", cmsis, f, exp001_blocks[i], false, false);
        time_exp001("exp001_ram", c, f, exp001_blocks[i], false, false);
    }
    fflush(stdout);
    return true;
}

static void report_begin(uint32_t sequence, uint32_t reset_flags, bool ok)
{
    printf("{\"type\":\"begin\",\"experiment\":5,\"protocol\":3,"
           "\"platform\":\"NUCLEO-F767ZI\",\"mode\":\"checks\",\"sequence\":%" PRIu32 ",\"clock_ok\":%s,"
           "\"compiler\":\"%s\",\"fixture_sha256\":\"%s\",\"core_hz\":%" PRIu32 ","
           "\"reset_flags\":%" PRIu32 ",\"rcc_cr\":%" PRIu32 ",\"rcc_pllcfgr\":%" PRIu32 ","
           "\"rcc_cfgr\":%" PRIu32 ",\"pwr_cr1\":%" PRIu32 ",\"pwr_csr1\":%" PRIu32 ","
           "\"flash_acr\":%" PRIu32 ",\"scb_ccr\":%" PRIu32 ",\"scb_cpacr\":%" PRIu32 ","
           "\"systick_ctrl\":%" PRIu32 ",\"systick_load\":%" PRIu32 ",\"dwt_ctrl\":%" PRIu32 ","
           "\"primask\":%" PRIu32 ",\"context_bytes\":%u,\"io_buffer_bytes\":%u}\n",
           sequence, ok ? "true" : "false", "gcc " __VERSION__, fixture_sha256, SystemCoreClock,
           reset_flags, RCC->CR, RCC->PLLCFGR, RCC->CFGR, PWR->CR1, PWR->CSR1,
           FLASH->ACR, SCB->CCR, SCB->CPACR, SysTick->CTRL, SysTick->LOAD, DWT->CTRL,
           __get_PRIMASK(), (unsigned)sizeof(context), (unsigned)(sizeof(input) + sizeof(output)));
}

int main(void)
{
    const uint32_t reset_flags = RCC->CSR & 0xfe000000u;
    RCC->CSR |= RCC_CSR_RMVF;
#if EXP005_CACHES
    SCB_EnableICache();
    SCB_EnableDCache();
#endif
    const bool clock_ok = board_clock_init();
    board_io_init();
    setvbuf(stdout, NULL, _IONBF, 0);
    const bool dwt_ok = cycle_counter_start();
    uint32_t sequence = 0;
    for (;;) {
        const uint32_t start = board_tick_ms();
        while (board_tick_ms() - start < 3000u) { __NOP(); }
        report_begin(sequence++, reset_flags, clock_ok && dwt_ok);
        const bool checks_ok = run_checks();
        const bool timing_ok = clock_ok && dwt_ok && run_benchmarks();
        printf("{\"type\":\"end\",\"pass\":%s}\n", checks_ok && timing_ok ? "true" : "false");
        board_toggle_led();
    }
}
