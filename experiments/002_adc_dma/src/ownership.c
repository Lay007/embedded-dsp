#include "ownership.h"
#include <string.h>

void stream_reset(stream_ownership *state)
{
    memset(state, 0, sizeof(*state));
}

bool stream_boundary(stream_ownership *state, uint32_t half, uint32_t cycles)
{
    if (half > 1 || half != state->expected_half) {
        ++state->order_errors;
        return false;
    }
    state->expected_half ^= 1u;
    const uint32_t writing = 1u << (half ^ 1u);
    if (state->ready & writing) {
        ++state->overwritten;
        state->ready &= ~writing;
    }
    state->sequence[half] = ++state->produced;
    state->completed_at[half] = cycles;
    state->ready |= 1u << half;
    return true;
}

bool stream_take(stream_ownership *state, uint32_t half, uint32_t *sequence, uint32_t *gap)
{
    if (half > 1 || state->inflight || !(state->ready & (1u << half))) {
        return false;
    }
    *sequence = state->sequence[half];
    *gap = *sequence - state->last_claimed - 1u;
    state->gaps += *gap;
    state->last_claimed = *sequence;
    state->ready &= ~(1u << half);
    ++state->claimed;
    state->inflight = 1;
    return true;
}

bool stream_done(stream_ownership *state)
{
    if (!state->inflight) {
        return false;
    }
    state->inflight = 0;
    ++state->processed;
    return true;
}

int stream_inactive_half(uint32_t ndtr)
{
    if (!ndtr || ndtr > STREAM_SAMPLES) {
        return -1;
    }
    return ndtr > STREAM_BLOCK ? 1 : 0;
}

bool stream_copy_window(uint32_t now, uint32_t completed, uint32_t period, uint32_t reserve)
{
    return period > reserve && now - completed < period - reserve;
}
