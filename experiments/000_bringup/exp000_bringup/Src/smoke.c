#include "smoke.h"
#include "board.h"
#include "cycle_counter.h"
#include "stm32f7xx.h"
#include "dsp/basic_math_functions.h"
#include <inttypes.h>
#include <stdio.h>

#define REPETITIONS 32u

static const float32_t a_f32[] = {1.0f, -2.0f, 0.5f, 4.0f};
static const float32_t b_f32[] = {2.0f, -3.0f, 2.0f, 1.0f};
static const q15_t a_q15[] = {16384, -8192, 4096, 2048};
static const q15_t b_q15[] = {8192, 16384, 4096, 8192};

static q63_t reference_q15;
static q63_t measured_q15;
static float32_t reference_f32;
static float32_t measured_f32;
static uint32_t interval_cycles;
static volatile uint32_t integer_sink;
static volatile float float_sink;
static volatile double double_sink;

static void empty(void)
{
    __COMPILER_BARRIER();
}

static void nop_loop(void)
{
    for (uint32_t i = 0; i < 64u; ++i) {
        __NOP();
    }
}

static void integer_work(void)
{
    uint32_t accum = integer_sink;
    for (uint32_t i = 0; i < 64u; ++i) {
        accum = accum * 33u + i;
    }
    integer_sink = accum;
}

static void float_work(void)
{
    float accum = float_sink;
    for (uint32_t i = 0; i < 64u; ++i) {
        accum = accum * 0.5f + (float)i;
    }
    float_sink = accum;
}

static void double_work(void)
{
    double accum = double_sink;
    for (uint32_t i = 0; i < 64u; ++i) {
        accum = accum * 0.5 + (double)i;
    }
    double_sink = accum;
}

static void dot_f32(void)
{
    arm_dot_prod_f32(a_f32, b_f32, 4u, &measured_f32);
}

static void dot_q15(void)
{
    arm_dot_prod_q15(a_q15, b_q15, 4u, &measured_q15);
}

static struct {
    const char *name;
    void (*run)(void);
    uint32_t cycles[REPETITIONS];
} workloads[] = {
    {.name = "overhead", .run = empty},
    {.name = "nop", .run = nop_loop},
    {.name = "integer", .run = integer_work},
    {.name = "float32", .run = float_work},
    {.name = "float64", .run = double_work},
    {.name = "dot_f32", .run = dot_f32},
    {.name = "dot_q15", .run = dot_q15},
};

static const uint32_t interval_ms = 32u;

void smoke_run(void)
{
    reference_f32 = 0.0f;
    reference_q15 = 0;
    for (uint32_t i = 0; i < 4u; ++i) {
        reference_f32 += a_f32[i] * b_f32[i];
        reference_q15 += (q63_t)a_q15[i] * b_q15[i];
    }
    dot_f32();
    dot_q15();

    for (unsigned int i = 0; i < sizeof workloads / sizeof workloads[0]; ++i) {
        for (unsigned int j = 0; j < REPETITIONS; ++j) {
            const uint32_t start = cycle_counter_read();
            workloads[i].run();
            workloads[i].cycles[j] = cycle_counter_elapsed(start, cycle_counter_read());
        }
    }

    // Start on a SysTick boundary so the comparison covers whole milliseconds.
    board_wait_tick();
    const uint32_t first_tick = board_tick_ms();
    const uint32_t start = cycle_counter_read();
    while (board_tick_ms() - first_tick < interval_ms) {
        __NOP();
    }
    interval_cycles = cycle_counter_elapsed(start, cycle_counter_read());
}

static void report_cycles(const char *name, const uint32_t cycles[REPETITIONS])
{
    uint32_t sorted[REPETITIONS];
    for (unsigned int i = 0; i < REPETITIONS; ++i) {
        unsigned int slot = i;
        while (slot > 0u && sorted[slot - 1u] > cycles[i]) {
            sorted[slot] = sorted[slot - 1u];
            --slot;
        }
        sorted[slot] = cycles[i];
    }
    printf("TIMING,workload=%s,min=%" PRIu32 ",median=%" PRIu32
           ",p95=%" PRIu32 ",p99=%" PRIu32 ",max=%" PRIu32 ",cycles=",
           name, sorted[0], sorted[(REPETITIONS - 1u) / 2u], sorted[30],
           sorted[31], sorted[REPETITIONS - 1u]);
    for (unsigned int i = 0; i < REPETITIONS; ++i) {
        printf("%s%" PRIu32, i ? "|" : "", cycles[i]);
    }
    printf("\r\n");
}

void smoke_report(bool dwt_running)
{
    if (!dwt_running) {
        return;
    }
    // Use a matching long long conversion when packaged Newlib omits PRId64.
    printf("DSP,f32_ok=%u,f32_x8=%ld,f32_reference_x8=%ld,"
           "q15_ok=%u,q15=%lld,q15_reference=%lld\r\n",
           measured_f32 == reference_f32, (long)(measured_f32 * 8.0f),
           (long)(reference_f32 * 8.0f), measured_q15 == reference_q15,
           (long long)measured_q15, (long long)reference_q15);

    for (unsigned int i = 0; i < sizeof workloads / sizeof workloads[0]; ++i) {
        report_cycles(workloads[i].name, workloads[i].cycles);
    }

    const uint32_t expected_cycles = SystemCoreClock / 1000u * interval_ms;
    const uint32_t tolerance = expected_cycles / 50u;
    const bool valid = interval_cycles >= expected_cycles - tolerance &&
                       interval_cycles <= expected_cycles + tolerance;
    printf("CLOCK_CHECK,interval_ms=%" PRIu32 ",cycles=%" PRIu32
           ",expected_cycles=%" PRIu32 ",elapsed_us=%" PRIu32 ",within_2pct=%u\r\n",
           interval_ms, interval_cycles, expected_cycles,
           (uint32_t)cycle_counter_microseconds(interval_cycles, SystemCoreClock), valid);
}
