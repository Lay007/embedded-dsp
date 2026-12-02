#ifndef EXP000_BOARD_H
#define EXP000_BOARD_H

#include <stdbool.h>
#include <stdint.h>

bool board_clock_init(void);
void board_io_init(void);
void board_toggle_led(void);
uint32_t board_apb_hz(uint32_t prescaler_bits);
uint32_t board_tick_ms(void);
void board_wait_tick(void);

#endif
