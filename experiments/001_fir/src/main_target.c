#include "backend.h"
#include "board.h"
#include "cycle_counter.h"
#include "stm32f7xx.h"
#include <inttypes.h>
#include <stdio.h>

enum { WARMUP = 8, REPETITIONS = 101 };
static fir_backend backend;
static float input[EXP001_MAX_BLOCK], output[EXP001_MAX_BLOCK];
static volatile uint32_t sink;

void run_benchmarks(void)
{
    const size_t blocks[] = {16, 64, 128};
    const fir_process functions[] = {empty_process, portable_process, cmsis_process};
    const char *names[] = {"empty", "c", "cmsis"};
    const fir_fixture *noise_fixture = &fixtures[4];
    for (size_t b = 0; b < 3; ++b) {
        const size_t count = blocks[b];
        for (size_t n = 0; n < count; ++n) {
            input[n] = noise_fixture->input[n];
        }
        for (size_t impl = 0; impl < 3; ++impl) {
            uint32_t cycles[REPETITIONS];
            backend_init(&backend, noise_fixture);
            sink = 0;
            for (size_t r = 0; r < WARMUP + REPETITIONS; ++r) {
                __DSB();
                __ISB();
                const uint32_t start = cycle_counter_read();
                functions[impl](&backend, input, output, count);
                __DSB();
                __ISB();
                const uint32_t end = cycle_counter_read();
                if (r >= WARMUP) {
                    cycles[r - WARMUP] = cycle_counter_elapsed(start, end);
                }
                // Consume every output outside the timed interval; LTO is disabled.
                for (size_t n = 0; n < count; ++n) {
                    sink ^= sample_bits(output[n]);
                }
            }
            printf("{\"type\":\"timing\",\"implementation\":\"%s\",\"block\":%u,"
                   "\"warmup\":%u,\"sink\":%" PRIu32 ",\"cycles\":[",
                   names[impl], (unsigned)count, WARMUP, sink);
            for (size_t r = 0; r < REPETITIONS; ++r) {
                printf("%s%" PRIu32, r ? "," : "", cycles[r]);
            }
            puts("]}");
        }
    }
}

static void report_begin(uint32_t sequence, uint32_t reset_flags, bool ok)
{
    printf("{\"type\":\"begin\",\"experiment\":1,\"protocol\":1,"
           "\"platform\":\"NUCLEO-F767ZI\",\"sequence\":%" PRIu32 ",\"clock_ok\":%s,"
           "\"compiler\":\"%s\",\"fixture_sha256\":\"%s\",\"core_hz\":%" PRIu32 ","
           "\"reset_flags\":%" PRIu32 ",\"rcc_cr\":%" PRIu32 ",\"rcc_pllcfgr\":%" PRIu32 ","
           "\"rcc_cfgr\":%" PRIu32 ",\"pwr_cr1\":%" PRIu32 ",\"pwr_csr1\":%" PRIu32 ","
           "\"flash_acr\":%" PRIu32 ",\"scb_ccr\":%" PRIu32 ",\"scb_cpacr\":%" PRIu32 ","
           "\"systick_ctrl\":%" PRIu32 ",\"systick_load\":%" PRIu32 ",\"dwt_ctrl\":%" PRIu32 ","
           "\"primask\":%" PRIu32 ",\"backend_bytes\":%u,\"benchmark_buffers_bytes\":%u}\n",
           sequence, ok ? "true" : "false", __VERSION__, EXP001_FIXTURE_SHA, SystemCoreClock,
           reset_flags, RCC->CR, RCC->PLLCFGR, RCC->CFGR, PWR->CR1, PWR->CSR1,
           FLASH->ACR, SCB->CCR, SCB->CPACR, SysTick->CTRL, SysTick->LOAD, DWT->CTRL,
           __get_PRIMASK(), (unsigned)sizeof(backend), (unsigned)(sizeof(input) + sizeof(output)));
}

int main(void)
{
    const uint32_t reset_flags = RCC->CSR & 0xfe000000u;
    RCC->CSR |= RCC_CSR_RMVF;
    const bool clock_ok = board_clock_init();
    board_io_init();
    setvbuf(stdout, NULL, _IONBF, 0);
    const bool dwt_ok = cycle_counter_start();
    uint32_t sequence = 0;
    for (;;) {
        const uint32_t start = board_tick_ms();
        while (board_tick_ms() - start < 3000u) { __NOP(); }
        report_begin(sequence++, reset_flags, clock_ok && dwt_ok);
        const bool api_ok = run_api_checks();
        const bool suite_ok = run_suite();
        if (clock_ok && dwt_ok) {
            run_benchmarks();
        }
        printf("{\"type\":\"end\",\"pass\":%s}\n",
               clock_ok && dwt_ok && api_ok && suite_ok ? "true" : "false");
        board_toggle_led();
    }
}
