#ifndef EXP002_OWNERSHIP_H
#define EXP002_OWNERSHIP_H
#include <stdbool.h>
#include <stdint.h>

enum { STREAM_BLOCK = 64, STREAM_SAMPLES = 128 };
typedef struct {
    volatile uint32_t produced, claimed, processed, overwritten, gaps;
    volatile uint32_t ready, sequence[2], completed_at[2];
    volatile uint32_t last_claimed, inflight, expected_half, order_errors;
} stream_ownership;

/* Callers serialize ISR/main access. DMA can still run during a CPU critical
 * section: copy from an inactive half and validate NDTR/flags afterwards. */
void stream_reset(stream_ownership *state);
bool stream_boundary(stream_ownership *state, uint32_t half, uint32_t cycles);
bool stream_take(stream_ownership *state, uint32_t half, uint32_t *sequence, uint32_t *gap);
bool stream_done(stream_ownership *state);
int stream_inactive_half(uint32_t ndtr);
bool stream_copy_window(uint32_t now, uint32_t completed, uint32_t period, uint32_t reserve);
#endif
