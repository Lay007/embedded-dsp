#include "acquisition.h"
#include "board.h"
#include "cycle_counter.h"
#include "fixtures.h"
#include "telemetry.h"
#include "dsp/filtering_functions.h"
#include "stm32f7xx.h"
#include <math.h>
#include <string.h>

static uint16_t adc_record[EXP003_SAMPLES];
static float filtered_record[EXP003_SAMPLES], input[EXP003_BLOCK];
static float coefficients[31], filter_state[31 + EXP003_BLOCK - 1];
static uint32_t cycles[LOOPBACK_BLOCKS], service[LOOPBACK_BLOCKS];
static arm_fir_instance_f32 filter;
static json_line line;
static uint32_t reset_flags;
static bool setup;

static void send(void)
{
    json_send(&line);
    // Export occurs outside acquisition; wait rather than overflowing the TX ring.
    while (!telemetry_empty()) { __NOP(); }
}

static void begin(void)
{
    json_begin(&line, "begin");
    json_field(&line, "experiment", 3); json_field(&line, "protocol", 1);
    json_string(&line, "platform", "NUCLEO-F767ZI"); json_string(&line, "compiler", __VERSION__);
    json_string(&line, "contract_sha256", EXP003_CONTRACT_SHA);
    json_string(&line, "stimuli_sha256", EXP003_STIMULI_SHA);
    json_string(&line, "fixture_sha256", EXP003_FIR_SHA);
    json_field(&line, "core_hz", SystemCoreClock); json_bool(&line, "clock_ok", setup);
    json_field(&line, "device", DBGMCU->IDCODE & 0xfffu); json_field(&line, "revision", DBGMCU->IDCODE >> 16);
    json_field(&line, "reset_flags", reset_flags); json_field(&line, "rcc_cr", RCC->CR);
    json_field(&line, "rcc_cfgr", RCC->CFGR); json_field(&line, "rcc_pllcfgr", RCC->PLLCFGR);
    json_field(&line, "pwr_cr1", PWR->CR1); json_field(&line, "pwr_csr1", PWR->CSR1);
    json_field(&line, "flash_acr", FLASH->ACR); json_field(&line, "scb_ccr", SCB->CCR);
    json_field(&line, "scb_cpacr", SCB->CPACR); json_field(&line, "systick_ctrl", SysTick->CTRL);
    json_field(&line, "systick_load", SysTick->LOAD); json_field(&line, "dwt_ctrl", DWT->CTRL);
    json_field(&line, "primask", __get_PRIMASK());
    json_field(&line, "gpio_moder_before", gpio_moder_before); json_field(&line, "gpio_moder", GPIOA->MODER);
    json_field(&line, "gpio_pupdr_before", gpio_pupdr_before); json_field(&line, "gpio_pupdr", GPIOA->PUPDR);
    send();
}

static void case_begin(const stimulus_case *stimulus)
{
    json_begin(&line, "case_begin"); json_string(&line, "case", stimulus->name);
    json_field(&line, "samples", EXP003_SAMPLES); json_field(&line, "block", EXP003_BLOCK);
    json_field(&line, "sample_rate_hz", EXP003_SAMPLE_RATE_HZ); json_field(&line, "table_samples", stimulus->count);
    json_field(&line, "adc_ccr", ADC->CCR); json_field(&line, "adc_cr1", ADC1->CR1);
    json_field(&line, "adc_cr2", ADC1->CR2); json_field(&line, "adc_smpr2", ADC1->SMPR2);
    json_field(&line, "adc_sqr3", ADC1->SQR3); json_field(&line, "dac_cr", DAC->CR);
    json_field(&line, "dac_dhr", DAC->DHR12R1); json_field(&line, "tim_psc", TIM2->PSC);
    json_field(&line, "tim_arr", TIM2->ARR); json_field(&line, "tim_ccr2", TIM2->CCR2);
    json_field(&line, "tim_cr2", TIM2->CR2); json_field(&line, "tim_ccmr1", TIM2->CCMR1);
    json_field(&line, "tim_ccer", TIM2->CCER); json_field(&line, "adc_dma_cr", DMA2_Stream0->CR);
    json_field(&line, "adc_dma_address", loopback_adc_address()); json_field(&line, "adc_dma_ndtr", DMA2_Stream0->NDTR);
    json_field(&line, "adc_dma_par", DMA2_Stream0->PAR); json_field(&line, "dac_dma_cr", DMA1_Stream5->CR);
    json_field(&line, "dac_dma_address", loopback_dac_address()); json_field(&line, "dac_dma_ndtr", DMA1_Stream5->NDTR);
    json_field(&line, "dac_dma_par", DMA1_Stream5->PAR);
    send();
}

static void export_chunk(const stimulus_case *stimulus, uint32_t block)
{
    const uint32_t offset = block * EXP003_BLOCK;
    json_begin(&line, "chunk"); json_string(&line, "case", stimulus->name);
    json_field(&line, "block", block); json_field(&line, "first_sample", offset);
    json_field(&line, "processing_cycles", cycles[block]); json_field(&line, "service_cycles", service[block]);
    json_text(&line, ",\"adc\":[");
    for (size_t n = 0; n < EXP003_BLOCK; ++n) {
        if (n) { json_text(&line, ","); } json_u64(&line, adc_record[offset + n]);
    }
    json_text(&line, "],\"output_hex\":[");
    for (size_t n = 0; n < EXP003_BLOCK; ++n) {
        uint32_t bits; memcpy(&bits, &filtered_record[offset + n], sizeof(bits));
        if (n) { json_text(&line, ","); } json_hex(&line, bits);
    }
    json_text(&line, "]"); send();
}

static bool run_case(const stimulus_case *stimulus)
{
    arm_fir_init_f32(&filter, 31, coefficients, filter_state, EXP003_BLOCK);
    loopback_prepare(stimulus);
    case_begin(stimulus);
    uint32_t captured = 0, finite_errors = 0, range_errors = 0, sequence_errors = 0, deadlines = 0;
    const uint32_t tx_start = telemetry_drops();
    const uint32_t tick_start = board_tick_ms();
    loopback_start();
    while (captured < LOOPBACK_BLOCKS && !loopback_failed() && board_tick_ms() - tick_start < 1000u) {
        uint32_t sequence, completed;
        const uint32_t start = cycle_counter_read();
        const uint32_t offset = captured * EXP003_BLOCK;
        if (!loopback_copy(adc_record + offset, &sequence, &completed)) { continue; }
        if (sequence != captured + 1u) { ++sequence_errors; }
        for (size_t n = 0; n < EXP003_BLOCK; ++n) {
            if (adc_record[offset + n] > 4095u) { ++range_errors; }
            input[n] = (float)adc_record[offset + n] * (1.0f / 4095.0f);
        }
        arm_fir_f32(&filter, input, filtered_record + offset, EXP003_BLOCK);
        for (size_t n = 0; n < EXP003_BLOCK; ++n) { if (!isfinite(filtered_record[offset + n])) { ++finite_errors; } }
        __DSB(); __ISB();
        const uint32_t end = cycle_counter_read();
        cycles[captured] = end - start; service[captured] = end - completed;
        if (service[captured] >= LOOPBACK_PERIOD_CYCLES) { ++deadlines; }
        (void)stream_done(&ownership);
        ++captured;
    }
    loopback_stop();
    const uint32_t elapsed = board_tick_ms() - tick_start;
    bool ok = captured == LOOPBACK_BLOCKS && ownership.produced == LOOPBACK_BLOCKS &&
        ownership.processed == LOOPBACK_BLOCKS && !ownership.ready && !ownership.inflight &&
        !loopback_failed() && !finite_errors && !range_errors && !sequence_errors && !deadlines;
    for (uint32_t block = 0; block < captured; ++block) { export_chunk(stimulus, block); }
    ok = ok && telemetry_drops() == tx_start;
    json_begin(&line, "case_end"); json_string(&line, "case", stimulus->name); json_bool(&line, "pass", ok);
    json_field(&line, "elapsed_ms", elapsed); json_field(&line, "captured_blocks", captured);
    json_field(&line, "produced", ownership.produced); json_field(&line, "claimed", ownership.claimed);
    json_field(&line, "processed", ownership.processed); json_field(&line, "overwritten", ownership.overwritten);
    json_field(&line, "gaps", ownership.gaps); json_field(&line, "ready", ownership.ready);
    json_field(&line, "inflight", ownership.inflight); json_field(&line, "order_errors", ownership.order_errors);
    json_field(&line, "adc_overruns", health.adc_overruns); json_field(&line, "adc_dma_errors", health.adc_dma_errors);
    json_field(&line, "dac_underruns", health.dac_underruns); json_field(&line, "dac_dma_errors", health.dac_dma_errors);
    json_field(&line, "coalesced", health.coalesced); json_field(&line, "irq_late", health.irq_late);
    json_field(&line, "copy_rejects", health.copy_rejects); json_field(&line, "stale_deferred", health.stale_deferred);
    json_field(&line, "finite_errors", finite_errors); json_field(&line, "range_errors", range_errors);
    json_field(&line, "sequence_errors", sequence_errors); json_field(&line, "deadline_misses", deadlines);
    json_field(&line, "telemetry_drops", telemetry_drops() - tx_start);
    json_field(&line, "max_copy_cycles", health.max_copy_cycles); json_field(&line, "max_irq_delta", health.max_irq_delta);
    json_field(&line, "adc_stop_flags", health.adc_stop_flags); json_field(&line, "dac_stop_flags", health.dac_stop_flags);
    json_field(&line, "adc_stop_ndtr", health.adc_stop_ndtr); json_field(&line, "dac_stop_ndtr", health.dac_stop_ndtr);
    json_bool(&line, "guards", loopback_guards()); send();
    return ok;
}

int main(void)
{
    reset_flags = RCC->CSR & 0xfe000000u; RCC->CSR |= RCC_CSR_RMVF;
    const bool clock_ok = board_clock_init(); board_io_init();
    const bool dwt_ok = cycle_counter_start(); telemetry_init();
    setup = clock_ok && dwt_ok && loopback_init();
    for (size_t n = 0; n < 31; ++n) { coefficients[n] = fixtures[0].coefficients[30 - n]; }
    json_begin(&line, "ready"); json_field(&line, "experiment", 3); json_bool(&line, "setup", setup); send();
    for (;;) {
        if (telemetry_command() != 'R') { continue; }
        if (!setup) { json_begin(&line, "ready"); json_bool(&line, "setup", false); send(); continue; }
        begin();
        bool ok = true;
        for (size_t n = 0; n < EXP003_CASES && ok; ++n) { ok = run_case(&stimuli[n]); }
        json_begin(&line, "end"); json_bool(&line, "pass", ok); send(); board_toggle_led();
    }
}
