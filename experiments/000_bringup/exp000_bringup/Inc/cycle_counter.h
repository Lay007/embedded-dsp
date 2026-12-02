#ifndef EXP000_CYCLE_COUNTER_H
#define EXP000_CYCLE_COUNTER_H

#include <stdbool.h>
#include <stdint.h>

bool cycle_counter_start(void);
uint32_t cycle_counter_read(void);
uint32_t cycle_counter_elapsed(uint32_t start, uint32_t end);
double cycle_counter_seconds(uint32_t cycles, uint32_t core_hz);
double cycle_counter_microseconds(uint32_t cycles, uint32_t core_hz);

#endif
