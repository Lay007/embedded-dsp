#ifndef EXP003_ACQUISITION_H
#define EXP003_ACQUISITION_H
#include "ownership.h"
#include "stimuli.h"

enum { LOOPBACK_PERIOD_CYCLES = EXP003_CORE_HZ / EXP003_SAMPLE_RATE_HZ * EXP003_BLOCK,
       LOOPBACK_RESERVE_CYCLES = 64000, LOOPBACK_BLOCKS = EXP003_SAMPLES / EXP003_BLOCK };
extern stream_ownership ownership;
typedef struct {
    volatile uint32_t adc_overruns, adc_dma_errors, dac_underruns, dac_dma_errors;
    volatile uint32_t coalesced, irq_late, copy_rejects, stale_deferred, last_deferred;
    volatile uint32_t max_copy_cycles, max_irq_delta, last_irq;
    volatile uint32_t adc_stop_flags, dac_stop_flags, adc_stop_ndtr, dac_stop_ndtr;
} loopback_health;
extern loopback_health health;
extern uint32_t gpio_moder_before, gpio_pupdr_before;
bool loopback_init(void);
void loopback_prepare(const stimulus_case *stimulus);
void loopback_start(void);
void loopback_stop(void);
bool loopback_copy(uint16_t output[STREAM_BLOCK], uint32_t *sequence, uint32_t *completed_at);
bool loopback_failed(void);
bool loopback_guards(void);
uint32_t loopback_adc_address(void);
uint32_t loopback_dac_address(void);
#endif
