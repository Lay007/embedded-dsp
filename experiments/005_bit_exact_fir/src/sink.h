#ifndef EXP005_SINK_H
#define EXP005_SINK_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>

/* Fold every byte of a buffer into a checksum. The outputs are float or int16_t
 * objects, so reading them through uint32_t * would break the C11 aliasing rule
 * (6.5p7). memcpy is valid for any effective type, alignment and length. The
 * rotation keeps equal blocks from cancelling each other. */
static inline uint32_t sink_fold(uint32_t sink, const void *data, size_t bytes)
{
    const unsigned char *from = data;
    while (bytes) {
        const size_t count = bytes < sizeof(uint32_t) ? bytes : sizeof(uint32_t);
        uint32_t word = 0; /* a short tail is padded with zeros */
        memcpy(&word, from, count);
        sink = (sink << 1 | sink >> 31) ^ word;
        from += count;
        bytes -= count;
    }
    return sink;
}

#endif
