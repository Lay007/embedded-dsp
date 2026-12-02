#include "board.h"
#include "stm32f7xx.h"

static volatile uint32_t tick_ms;

#if EXP000_CLOCK_MHZ == 216
static bool wait_register(volatile const uint32_t *reg, uint32_t mask, uint32_t value)
{
    // Bound waits even before the millisecond timebase is running.
    for (uint32_t i = 0; i < 1000000u; ++i) {
        if ((*reg & mask) == value) {
            return true;
        }
    }
    return false;
}

static bool select_pll(void)
{
    RCC->APB1ENR |= RCC_APB1ENR_PWREN;
    (void)RCC->APB1ENR;
    PWR->CR1 |= PWR_CR1_VOS;
    // HSI / 16 * 432 / 2 = 216 MHz. PLLQ is set to 9 for a nominal 48 MHz.
    MODIFY_REG(RCC->PLLCFGR, RCC_PLLCFGR_PLLM | RCC_PLLCFGR_PLLN | RCC_PLLCFGR_PLLP |
               RCC_PLLCFGR_PLLSRC | RCC_PLLCFGR_PLLQ,
               (16u << RCC_PLLCFGR_PLLM_Pos) |
                   (432u << RCC_PLLCFGR_PLLN_Pos) |
                   (9u << RCC_PLLCFGR_PLLQ_Pos));
    RCC->CR |= RCC_CR_PLLON;
    if (!wait_register(&RCC->CR, RCC_CR_PLLRDY, RCC_CR_PLLRDY)) {
        return false;
    }

    PWR->CR1 |= PWR_CR1_ODEN;
    if (!wait_register(&PWR->CSR1, PWR_CSR1_ODRDY, PWR_CSR1_ODRDY)) {
        return false;
    }
    PWR->CR1 |= PWR_CR1_ODSWEN;
    if (!wait_register(&PWR->CSR1, PWR_CSR1_ODSWRDY, PWR_CSR1_ODSWRDY)) {
        return false;
    }

    // Seven wait states apply at 216 MHz in the board's 2.7–3.6 V supply range.
    MODIFY_REG(FLASH->ACR, FLASH_ACR_LATENCY, FLASH_ACR_LATENCY_7WS);
    if (!wait_register(&FLASH->ACR, FLASH_ACR_LATENCY, FLASH_ACR_LATENCY_7WS)) {
        return false;
    }
    MODIFY_REG(RCC->CFGR, RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2,
               RCC_CFGR_PPRE1_DIV4 | RCC_CFGR_PPRE2_DIV2);
    MODIFY_REG(RCC->CFGR, RCC_CFGR_SW, RCC_CFGR_SW_PLL);
    return wait_register(&RCC->CFGR, RCC_CFGR_SWS, RCC_CFGR_SWS_PLL);
}
#endif

bool board_clock_init(void)
{
    bool clock_ok = true;
#if EXP000_CLOCK_MHZ == 216
    clock_ok = select_pll();
#endif
    SystemCoreClockUpdate();
    return SysTick_Config(SystemCoreClock / 1000u) == 0u && clock_ok;
}

uint32_t board_apb_hz(uint32_t prescaler_bits)
{
    return SystemCoreClock >> APBPrescTable[prescaler_bits & 7u];
}

void board_io_init(void)
{
    RCC->AHB1ENR |= RCC_AHB1ENR_GPIOBEN | RCC_AHB1ENR_GPIODEN;
    (void)RCC->AHB1ENR;
    MODIFY_REG(GPIOB->MODER, GPIO_MODER_MODER0, GPIO_MODER_MODER0_0);

    RCC->APB1ENR |= RCC_APB1ENR_USART3EN;
    (void)RCC->APB1ENR;
    // PD8/PD9 AF7 use the ST-LINK VCP routing on MB1137.
    MODIFY_REG(GPIOD->AFR[1], 0xffu, 0x77u);
    MODIFY_REG(GPIOD->MODER, GPIO_MODER_MODER8 | GPIO_MODER_MODER9,
               GPIO_MODER_MODER8_1 | GPIO_MODER_MODER9_1);
    MODIFY_REG(RCC->DCKCFGR2, RCC_DCKCFGR2_USART3SEL, 0u);
    USART3->BRR = (board_apb_hz(RCC->CFGR >> RCC_CFGR_PPRE1_Pos) + 57600u) / 115200u;
    USART3->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

int __io_putchar(int ch)
{
    while ((USART3->ISR & USART_ISR_TXE) == 0u) {
    }
    USART3->TDR = (uint8_t)ch;
    return ch;
}

void board_toggle_led(void)
{
    GPIOB->ODR ^= GPIO_ODR_OD0;
}

void SysTick_Handler(void)
{
    ++tick_ms;
}

uint32_t board_tick_ms(void)
{
    return tick_ms;
}

void board_wait_tick(void)
{
    const uint32_t start = tick_ms;
    while (tick_ms == start) {
        __NOP();
    }
}

volatile struct {
    uint32_t exc_return;
    uint32_t stack;
    uint32_t cfsr;
    uint32_t hfsr;
    uint32_t mmfar;
    uint32_t bfar;
} hardfault;

__attribute__((used, noreturn))
static void record_hardfault(uint32_t exc_return, uint32_t stack)
{
    hardfault.exc_return = exc_return;
    hardfault.stack = stack;
    hardfault.cfsr = SCB->CFSR;
    hardfault.hfsr = SCB->HFSR;
    hardfault.mmfar = SCB->MMFAR;
    hardfault.bfar = SCB->BFAR;
    // Leave the context available to GDB even when UART is unavailable.
    for (;;) {
        __NOP();
    }
}

__attribute__((naked))
void HardFault_Handler(void)
{
    __asm volatile(
        "tst lr, #4\n"
        "ite eq\n"
        "mrseq r1, msp\n"
        "mrsne r1, psp\n"
        "mov r0, lr\n"
        "b record_hardfault\n");
}
