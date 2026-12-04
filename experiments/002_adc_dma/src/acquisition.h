#ifndef EXP002_ACQUISITION_H
#define EXP002_ACQUISITION_H
#include "ownership.h"

enum { STREAM_RATE = 48000, STREAM_CORE_HZ = 216000000,
       STREAM_PERIOD_CYCLES = STREAM_CORE_HZ / STREAM_RATE * STREAM_BLOCK };
extern stream_ownership ownership;
typedef struct {
    volatile uint32_t dma_errors, adc_overruns, coalesced, irq_late, copy_rejects;
    volatile uint32_t max_copy_cycles, max_irq_delta, last_irq;
} acquisition_health;
extern acquisition_health acquisition;
bool acquisition_init(void);
void acquisition_start(void);
void acquisition_stop(void);
bool acquisition_copy(uint16_t output[STREAM_BLOCK], uint32_t *sequence,
                      uint32_t *gap, uint32_t *completed_at);
bool acquisition_failed(void);
uint32_t acquisition_buffer_address(void);
bool acquisition_guards(void);
#endif
