#ifndef EXP000_CLOCK_VALIDATION_H
#define EXP000_CLOCK_VALIDATION_H

#include <stdbool.h>
#include <stdint.h>

void clock_outputs_init(void);
void clock_validation_report(uint32_t sequence, bool rollover_ok);
bool clock_rollover_test(void);

#endif
