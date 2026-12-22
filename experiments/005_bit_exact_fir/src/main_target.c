#include "backend.h"
#include "board.h"
#include "cycle_counter.h"
#include "stm32f7xx.h"
#include <inttypes.h>
#include <stdio.h>
#include <string.h>

enum { WARMUP = 8, REPETITIONS = 1000 };
static fir_context context;
static union { float f32[MAX_BLOCK]; int16_t q15[MAX_BLOCK]; } input, output;
static uint32_t cycles[REPETITIONS];
static volatile uint32_t sink;

static void empty_process(fir_context *c, const void *in, void *out, size_t count)
{
    (void)c;
    (void)in;
    (void)out;
    (void)count;
}

static void time_backend(const fir_backend *b, const fir_fixture *f, size_t block, bool empty)
{
    void (*const process)(fir_context *, const void *, void *, size_t) =
        empty ? empty_process : b->process;
    for (size_t n = 0; n < block; ++n) {
        if (b->is_float) {
            input.f32[n] = (float)f->x[n] / 32768.0f;
        } else {
            input.q15[n] = f->x[n];
        }
    }
    (void)context_init(&context, b, f->h, f->taps);
    sink = 0;
    for (size_t r = 0; r < WARMUP + REPETITIONS; ++r) {
        __DSB();
        __ISB();
        const uint32_t start = cycle_counter_read();
        process(&context, &input, &output, block);
        __DSB();
        __ISB();
        const uint32_t end = cycle_counter_read();
        if (r >= WARMUP) cycles[r - WARMUP] = cycle_counter_elapsed(start, end);
        /* Consume every output outside the timed interval; LTO is disabled. */
        const uint32_t *words = (const uint32_t *)(const void *)&output;
        const size_t bytes = block * (b->is_float ? sizeof(float) : sizeof(int16_t));
        for (size_t i = 0; i < bytes / sizeof(uint32_t); ++i) sink ^= words[i];
    }
    printf("{\"type\":\"timing\",\"implementation\":\"%s\",\"taps\":%u,\"block\":%u,"
           "\"warmup\":%u,\"sink\":%" PRIu32 ",\"cycles\":[",
           empty ? "empty" : b->name, (unsigned)f->taps, (unsigned)block, WARMUP, sink);
    for (size_t r = 0; r < REPETITIONS; ++r) printf("%s%" PRIu32, r ? "," : "", cycles[r]);
    puts("]}");
}

static bool run_benchmarks(void)
{
    static const size_t blocks[] = {16, 32, 64, 128, 256};
    const fir_fixture *f = NULL;
    for (size_t c = 0; c < fixture_count; ++c) {
        if (!strcmp(fixtures[c].name, "random_lowpass")) f = &fixtures[c];
    }
    if (!f || f->taps != 31 || f->count < MAX_BLOCK) return false;
    for (size_t i = 0; i < sizeof(blocks) / sizeof(blocks[0]); ++i) {
        time_backend(&backends[0], f, blocks[i], true);
        for (size_t b = 0; b < backend_count; ++b) time_backend(&backends[b], f, blocks[i], false);
    }
    return true;
}

static void report_begin(uint32_t sequence, uint32_t reset_flags, bool ok)
{
    printf("{\"type\":\"begin\",\"experiment\":5,\"protocol\":1,"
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
