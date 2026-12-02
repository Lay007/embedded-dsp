#include "cycle_counter.h"
#include "stm32f7xx.h"

bool cycle_counter_start(void)
{
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    if ((DWT->CTRL & DWT_CTRL_NOCYCCNT_Msk) != 0u) {
        return false;
    }

    // Some Cortex-M7 implementations expose a software lock on the DWT.
    if ((DWT->LSR & 3u) == 3u) {
        DWT->LAR = 0xC5ACCE55u;
    }
    DWT->CTRL &= ~DWT_CTRL_CYCCNTENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
    __DSB();
    __ISB();
    const uint32_t start = cycle_counter_read();
    __NOP();
    __NOP();
    __NOP();
    return (DWT->CTRL & DWT_CTRL_CYCCNTENA_Msk) != 0u &&
           cycle_counter_read() != start;
}

uint32_t cycle_counter_read(void)
{
    __COMPILER_BARRIER();
    const uint32_t value = DWT->CYCCNT;
    __COMPILER_BARRIER();
    return value;
}

uint32_t cycle_counter_elapsed(uint32_t start, uint32_t end)
{
    // Unsigned subtraction handles rollover when the interval is shorter than 2^32 cycles.
    return end - start;
}

double cycle_counter_seconds(uint32_t cycles, uint32_t core_hz)
{
    return (double)cycles / (double)core_hz;
}

double cycle_counter_microseconds(uint32_t cycles, uint32_t core_hz)
{
    return cycle_counter_seconds(cycles, core_hz) * 1000000.0;
}
