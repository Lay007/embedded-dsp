#ifndef EXP005_SINK_H
#define EXP005_SINK_H

#include <stddef.h>
#include <stdint.h>

static const uint32_t SINK_START = 2166136261u;

static inline uint32_t sink_byte(uint32_t hash, unsigned char byte)
{
    return (hash ^ byte) * 16777619u;
}

/* Continue an FNV-1a hash with the call number and every byte of a buffer.
 * The earlier rotate-and-XOR checksum was linear: a periodic output cancelled
 * itself, so 1000 measured calls had no influence on the result. Each step here
 * maps distinct states to distinct states, so one changed byte always changes
 * the final value. Several changed bytes can collide, by chance only.
 * Reading through unsigned char is valid for any effective type (C11 6.5p7). */
static inline uint32_t sink_fold(uint32_t hash, uint32_t call, const void *data, size_t bytes)
{
    const unsigned char *from = data;
    for (int shift = 0; shift < 32; shift += 8) hash = sink_byte(hash, (unsigned char)(call >> shift));
    for (size_t i = 0; i < bytes; ++i) hash = sink_byte(hash, from[i]);
    return hash;
}

/* Complement every byte. A sample that the next call does not store then
 * differs from its previous value, whatever that value was. */
static inline void sink_invert(void *data, size_t bytes)
{
    unsigned char *at = data;
    for (size_t i = 0; i < bytes; ++i) at[i] = (unsigned char)~at[i];
}

#endif
