#include "ownership.h"
#include <assert.h>
#include <stdio.h>

static void invariant(const stream_ownership *s)
{
    const uint32_t pending = (s->ready & 1u) + ((s->ready >> 1) & 1u);
    assert(s->produced == s->claimed + s->overwritten + pending);
    assert(s->claimed == s->processed + s->inflight);
    assert(pending <= 1);
}

int main(void)
{
    stream_ownership s;
    uint32_t sequence, gap;
    stream_reset(&s);
    assert(stream_inactive_half(128) == 1 && stream_inactive_half(65) == 1);
    assert(stream_inactive_half(64) == 0 && stream_inactive_half(1) == 0);
    assert(stream_inactive_half(0) == -1 && stream_inactive_half(129) == -1);
    assert(!stream_take(&s, 0, &sequence, &gap) && !stream_done(&s));
    for (uint32_t n = 0; n < 10000; ++n) {
        const uint32_t half = n & 1u;
        assert(stream_boundary(&s, half, n));
        assert(stream_take(&s, half, &sequence, &gap));
        assert(sequence == n + 1 && gap == 0);
        assert(!stream_take(&s, half, &sequence, &gap));
        assert(stream_done(&s));
        invariant(&s);
    }
    assert(s.overwritten == 0 && s.gaps == 0);
    stream_reset(&s);
    for (uint32_t n = 0; n < 4; ++n) {
        assert(stream_boundary(&s, n & 1u, n));
        invariant(&s);
    }
    assert(s.overwritten == 3);
    assert(stream_take(&s, 1, &sequence, &gap) && sequence == 4 && gap == 3);
    assert(stream_done(&s));
    invariant(&s);
    assert(s.gaps == s.overwritten);
    // Replay the captured overload pattern: an almost-expired half must not
    // be claimed; the next boundary must count its loss before recovery.
    stream_reset(&s);
    assert(stream_boundary(&s, 0, 1000));
    assert(!stream_copy_window(271000, 1000, 288000, 64000));
    assert(s.claimed == 0 && s.ready == 1);
    assert(stream_boundary(&s, 1, 289000));
    assert(stream_copy_window(290000, 289000, 288000, 64000));
    assert(stream_take(&s, 1, &sequence, &gap) && sequence == 2 && gap == 1);
    assert(stream_done(&s) && s.overwritten == 1 && s.gaps == 1);
    invariant(&s);
    assert(stream_copy_window(223999, 0, 288000, 64000));
    assert(!stream_copy_window(224000, 0, 288000, 64000));
    assert(stream_copy_window(100, UINT32_MAX - 100, 288000, 64000));
    assert(!stream_copy_window(100, 0, 64000, 64000));
    assert(!stream_boundary(&s, 1, 5) && s.order_errors == 1);
    invariant(&s);

    stream_reset(&s);
    uint32_t rng = 0x767002u;
    for (uint32_t n = 0; n < 100000; ++n) {
        rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5;
        if ((rng & 3u) == 0) {
            assert(stream_boundary(&s, s.expected_half, n));
        } else if (s.inflight) {
            assert(stream_done(&s));
        } else if (s.ready) {
            const uint32_t half = s.ready & 1u ? 0 : 1;
            assert(stream_take(&s, half, &sequence, &gap));
        }
        invariant(&s);
    }
    puts("Ownership checks passed: normal, overwrite, inflight, ordering, NDTR, stale admission and 100000 interleavings");
    return 0;
}
