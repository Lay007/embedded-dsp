#include "acquisition.h"
#include "board.h"
#include "cycle_counter.h"
#include "fixtures.h"
#include "telemetry.h"
#include "dsp/filtering_functions.h"
#include "stm32f7xx.h"
#include <math.h>
#include <string.h>

static arm_fir_instance_f32 filter;
static float coefficients[31], state[31 + STREAM_BLOCK - 1];
static float input[STREAM_BLOCK], output[STREAM_BLOCK];
static uint16_t copied[STREAM_BLOCK], history[30];
static json_line line;
static const char *phase;
static uint32_t phase_started, filter_resets, finite_errors, range_errors, deadline_misses;
static uint32_t minimum_cycles, maximum_cycles, maximum_service, adc_min, adc_max;
static uint32_t telemetry_base, last_sequence;
static uint64_t total_cycles, adc_sum;
static bool clock_ok, dwt_ok;
static uint32_t reset_flags;

static void reset_filter(void)
{
    arm_fir_init_f32(&filter, 31, coefficients, state, STREAM_BLOCK);
    memset(history, 0, sizeof(history));
}

static void metadata(void)
{
    json_begin(&line, "begin");
    json_field(&line, "experiment", 2); json_field(&line, "protocol", 1);
    json_string(&line, "board", "NUCLEO-F767ZI");
    json_string(&line, "compiler", __VERSION__);
    json_string(&line, "fixture_sha256", EXP001_FIXTURE_SHA);
    json_field(&line, "device", DBGMCU->IDCODE & 0xfffu);
    json_field(&line, "revision", DBGMCU->IDCODE >> 16);
    json_field(&line, "reset_flags", reset_flags);
    json_field(&line, "core_hz", SystemCoreClock);
    json_bool(&line, "clock_ok", clock_ok && dwt_ok);
    json_field(&line, "rcc_cr", RCC->CR); json_field(&line, "rcc_cfgr", RCC->CFGR);
    json_field(&line, "rcc_pllcfgr", RCC->PLLCFGR);
    json_field(&line, "pwr_cr1", PWR->CR1); json_field(&line, "pwr_csr1", PWR->CSR1);
    json_field(&line, "flash_acr", FLASH->ACR); json_field(&line, "scb_ccr", SCB->CCR);
    json_field(&line, "scb_cpacr", SCB->CPACR); json_field(&line, "systick_ctrl", SysTick->CTRL);
    json_field(&line, "systick_load", SysTick->LOAD); json_field(&line, "dwt_ctrl", DWT->CTRL);
    json_field(&line, "primask", __get_PRIMASK());
    json_field(&line, "sample_rate_hz", STREAM_RATE); json_field(&line, "block", STREAM_BLOCK);
    json_field(&line, "adc_channel", 17); json_field(&line, "adc_ccr", ADC->CCR);
    json_field(&line, "adc_cr1", ADC1->CR1); json_field(&line, "adc_cr2", ADC1->CR2);
    json_field(&line, "adc_smpr1", ADC1->SMPR1); json_field(&line, "adc_sqr3", ADC1->SQR3);
    json_field(&line, "tim_psc", TIM2->PSC); json_field(&line, "tim_arr", TIM2->ARR);
    json_field(&line, "tim_cr2", TIM2->CR2);
    json_field(&line, "dma_address", acquisition_buffer_address());
    json_field(&line, "dma_cr", DMA2_Stream0->CR); json_field(&line, "dma_ndtr", DMA2_Stream0->NDTR);
    json_field(&line, "dma_par", DMA2_Stream0->PAR);
    json_send(&line);
}

static void report(const char *type)
{
    const uint32_t mask = __get_PRIMASK();
    __disable_irq();
    const stream_ownership snapshot = ownership;
    const acquisition_health health = acquisition;
    __set_PRIMASK(mask);
    json_begin(&line, type); json_string(&line, "phase", phase);
    json_field(&line, "elapsed_ms", board_tick_ms() - phase_started);
    json_field(&line, "produced", snapshot.produced); json_field(&line, "claimed", snapshot.claimed);
    json_field(&line, "processed", snapshot.processed); json_field(&line, "overwritten", snapshot.overwritten);
    json_field(&line, "gaps", snapshot.gaps); json_field(&line, "ready", snapshot.ready);
    json_field(&line, "inflight", snapshot.inflight); json_field(&line, "order_errors", snapshot.order_errors);
    json_field(&line, "dma_errors", health.dma_errors); json_field(&line, "adc_overruns", health.adc_overruns);
    json_field(&line, "coalesced", health.coalesced); json_field(&line, "irq_late", health.irq_late);
    json_field(&line, "copy_rejects", health.copy_rejects);
    json_field(&line, "max_copy_cycles", health.max_copy_cycles);
    json_field(&line, "max_irq_delta", health.max_irq_delta);
    json_field(&line, "stop_flags_before", health.stop_flags_before);
    json_field(&line, "stop_flags_after", health.stop_flags_after);
    json_field(&line, "stop_ndtr", health.stop_ndtr);
    json_field(&line, "stale_deferred", health.stale_deferred);
    json_field(&line, "filter_resets", filter_resets); json_field(&line, "finite_errors", finite_errors);
    json_field(&line, "range_errors", range_errors); json_field(&line, "deadline_misses", deadline_misses);
    json_field(&line, "min_cycles", snapshot.processed ? minimum_cycles : 0);
    json_field(&line, "max_cycles", maximum_cycles); json_field(&line, "sum_cycles", total_cycles);
    json_field(&line, "max_service_cycles", maximum_service);
    json_field(&line, "adc_min", snapshot.processed ? adc_min : 0); json_field(&line, "adc_max", adc_max);
    json_field(&line, "adc_sum", adc_sum); json_field(&line, "last_sequence", last_sequence);
    json_field(&line, "telemetry_drops", telemetry_drops() - telemetry_base);
    json_bool(&line, "guards", acquisition_guards());
    json_send(&line);
}

static void sample(uint32_t sequence)
{
    json_begin(&line, "sample"); json_string(&line, "phase", phase);
    json_field(&line, "sequence", sequence);
    json_text(&line, ",\"prefix\":[");
    for (size_t n = 0; n < 30; ++n) { if (n) { json_text(&line, ","); } json_u64(&line, history[n]); }
    json_text(&line, "],\"adc\":[");
    for (size_t n = 0; n < STREAM_BLOCK; ++n) { if (n) { json_text(&line, ","); } json_u64(&line, copied[n]); }
    json_text(&line, "],\"output_hex\":[");
    for (size_t n = 0; n < STREAM_BLOCK; ++n) {
        uint32_t bits; memcpy(&bits, &output[n], sizeof(bits));
        if (n) { json_text(&line, ","); } json_hex(&line, bits);
    }
    json_text(&line, "]"); json_send(&line);
}

static bool process_one(bool export_sample)
{
    uint32_t sequence, gap, completed;
    const uint32_t start = cycle_counter_read();
    if (!acquisition_copy(copied, &sequence, &gap, &completed)) { return false; }
    if (gap) { reset_filter(); ++filter_resets; }
    for (size_t n = 0; n < STREAM_BLOCK; ++n) {
        const uint16_t value = copied[n];
        if (value > 4095u) { ++range_errors; }
        if (value < adc_min) { adc_min = value; }
        if (value > adc_max) { adc_max = value; }
        adc_sum += value;
        input[n] = (float)value * (1.0f / 4095.0f);
    }
    arm_fir_f32(&filter, input, output, STREAM_BLOCK);
    for (size_t n = 0; n < STREAM_BLOCK; ++n) {
        if (!isfinite(output[n])) { ++finite_errors; }
    }
    __DSB(); __ISB();
    const uint32_t end = cycle_counter_read();
    const uint32_t cycles = end - start;
    const uint32_t service = end - completed;
    if (cycles < minimum_cycles) { minimum_cycles = cycles; }
    if (cycles > maximum_cycles) { maximum_cycles = cycles; }
    if (service > maximum_service) { maximum_service = service; }
    if (service >= STREAM_PERIOD_CYCLES) { ++deadline_misses; }
    total_cycles += cycles;
    (void)stream_done(&ownership);
    last_sequence = sequence;
    if (export_sample || gap) { sample(sequence); }
    memcpy(history, copied + STREAM_BLOCK - 30, sizeof(history));
    return true;
}

static bool run_phase(const char *name, bool inject)
{
    phase = name;
    reset_filter();
    filter_resets = finite_errors = range_errors = deadline_misses = 0;
    minimum_cycles = adc_min = UINT32_MAX;
    maximum_cycles = maximum_service = adc_max = last_sequence = 0;
    total_cycles = adc_sum = 0;
    telemetry_base = telemetry_drops();
    acquisition_start();
    phase_started = board_tick_ms();
    if (!inject) { metadata(); }
    report("phase_begin");
    uint32_t reported = 0, sampled = 0;
    bool first = true, injected = false;
    for (;;) {
        const uint32_t elapsed = board_tick_ms() - phase_started;
        const bool want_sample = first || elapsed - sampled >= 5000u;
        if (process_one(want_sample)) {
            if (want_sample) { sampled = elapsed; first = false; }
        }
        if (acquisition_failed() || finite_errors || range_errors) { break; }
        if (elapsed - reported >= 1000u) { report("status"); reported = elapsed; }
        if (inject && !injected && elapsed >= 2000u) {
            json_begin(&line, "injection"); json_string(&line, "phase", phase);
            json_field(&line, "elapsed_ms", elapsed); json_field(&line, "delay_cycles", 1080000);
            json_send(&line);
            const uint32_t start = cycle_counter_read();
            while (cycle_counter_read() - start < 1080000u) { __NOP(); }
            injected = true;
        }
        const int command = telemetry_command();
        if ((!inject && command == 'F') || (inject && elapsed >= 10000u)) { break; }
    }
    acquisition_stop();
    while (process_one(false)) { }
    report("phase_end");
    const bool clean = !acquisition_failed() && !finite_errors && !range_errors &&
        !deadline_misses && !acquisition.copy_rejects && telemetry_drops() == telemetry_base;
    return clean && (inject ? injected && ownership.overwritten >= 2u &&
                    ownership.gaps == ownership.overwritten && filter_resets >= 1u :
                    !ownership.overwritten && !ownership.gaps && !filter_resets);
}

int main(void)
{
    reset_flags = RCC->CSR & 0xfe000000u;
    RCC->CSR |= RCC_CSR_RMVF;
    clock_ok = board_clock_init(); board_io_init();
    dwt_ok = cycle_counter_start(); telemetry_init();
    const bool setup = clock_ok && dwt_ok && acquisition_init();
    for (size_t n = 0; n < 31; ++n) { coefficients[n] = fixtures[0].coefficients[30 - n]; }
    json_begin(&line, "ready"); json_field(&line, "experiment", 2); json_bool(&line, "setup", setup);
    json_send(&line);
    for (;;) {
        if (telemetry_command() == 'R' && setup) {
            const bool normal = run_phase("normal", false);
            while (!telemetry_empty()) { __NOP(); }
            const bool overload = normal && run_phase("overload", true);
            json_begin(&line, "end"); json_bool(&line, "pass", normal && overload); json_send(&line);
            board_toggle_led();
        }
    }
}
