#include "clock_validation.h"
#include "board.h"
#include "cycle_counter.h"
#include "stm32f7xx.h"
#include <inttypes.h>
#include <stdio.h>
#define HSI_VALUE 16000000u
#define HSE_VALUE 8000000u

typedef struct {
    uint32_t cr, pll, cfgr, dck1, dck2;
    uint32_t sysclk, hclk, pclk1, pclk2, timer;
    uint32_t m, n, p, q, pll_input, vco, ahb_div, apb1_div, apb2_div, sws;
} ClockSnapshot;

static ClockSnapshot clock_snapshot(void)
{
    ClockSnapshot c = {0};
    c.cr = RCC->CR;
    c.pll = RCC->PLLCFGR;
    c.cfgr = RCC->CFGR;
    c.dck1 = RCC->DCKCFGR1;
    c.dck2 = RCC->DCKCFGR2;
    c.m = c.pll & 63u;
    c.n = (c.pll >> 6) & 511u;
    c.p = (((c.pll >> 16) & 3u) + 1u) * 2u;
    c.q = (c.pll >> 24) & 15u;
    // This experiment uses HSI. HSE_VALUE is only a nominal fallback for diagnostics.
    const uint32_t source = (c.pll & RCC_PLLCFGR_PLLSRC) ? HSE_VALUE : HSI_VALUE;
    c.pll_input = c.m ? source / c.m : 0u;
    c.vco = c.m ? (uint32_t)((uint64_t)source * c.n / c.m) : 0u;
    c.sws = (c.cfgr >> 2) & 3u;
    switch (c.sws) {
    case 0: c.sysclk = HSI_VALUE; break;
    case 1: c.sysclk = HSE_VALUE; break;
    case 2: c.sysclk = c.vco / c.p; break;
    default: c.sysclk = 0u; break;
    }
    c.ahb_div = 1u << AHBPrescTable[(c.cfgr >> 4) & 15u];
    c.apb1_div = 1u << APBPrescTable[(c.cfgr >> 10) & 7u];
    c.apb2_div = 1u << APBPrescTable[(c.cfgr >> 13) & 7u];
    c.hclk = c.sysclk / c.ahb_div;
    c.pclk1 = c.hclk / c.apb1_div;
    c.pclk2 = c.hclk / c.apb2_div;
    if (c.dck1 & RCC_DCKCFGR1_TIMPRE) {
        c.timer = c.apb1_div <= 4u ? c.hclk : 4u * c.pclk1;
    } else {
        c.timer = c.apb1_div == 1u ? c.pclk1 : 2u * c.pclk1;
    }
    return c;
}

void clock_outputs_init(void)
{
#if EXP000_CLOCK_MHZ == 16
    RCC->APB1ENR |= RCC_APB1ENR_PWREN;
    (void)RCC->APB1ENR;
#endif
    const ClockSnapshot c = clock_snapshot();
    RCC->AHB1ENR |= RCC_AHB1ENR_GPIOAEN;
    (void)RCC->AHB1ENR;
    // PA0 AF1 is TIM2_CH1 on CN10-29. Other GPIOA fields retain their reset settings.
    MODIFY_REG(GPIOA->AFR[0], 15u, 1u);
    GPIOA->OTYPER &= ~1u;
    GPIOA->PUPDR &= ~3u;
    GPIOA->OSPEEDR &= ~3u;
    MODIFY_REG(GPIOA->MODER, 3u, 2u);
    RCC->APB1ENR |= RCC_APB1ENR_TIM2EN;
    (void)RCC->APB1ENR;
    RCC->APB1RSTR |= RCC_APB1RSTR_TIM2RST;
    RCC->APB1RSTR &= ~RCC_APB1RSTR_TIM2RST;
    TIM2->PSC = EXP000_PWM_FIXED ? 15u : c.timer / 1000000u - 1u;
    TIM2->ARR = 999u;
    TIM2->CCR1 = 500u;
    TIM2->CCMR1 = (6u << TIM_CCMR1_OC1M_Pos) | TIM_CCMR1_OC1PE;
    TIM2->CCER = TIM_CCER_CC1E;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->SR = 0u;
    TIM2->CR1 = TIM_CR1_ARPE | TIM_CR1_CEN;

#if EXP000_MCO2
    RCC->AHB1ENR |= RCC_AHB1ENR_GPIOCEN;
    (void)RCC->AHB1ENR;
    // MCO2 SYSCLK/5, PC9 AF0, high-speed push-pull. Reserve PC9 from SDMMC use.
    MODIFY_REG(RCC->CFGR, RCC_CFGR_MCO2 | RCC_CFGR_MCO2PRE, RCC_CFGR_MCO2PRE);
    MODIFY_REG(GPIOC->AFR[1], 15u << 4, 0u);
    GPIOC->OTYPER &= ~(1u << 9);
    MODIFY_REG(GPIOC->PUPDR, 3u << 18, 0u);
    MODIFY_REG(GPIOC->OSPEEDR, 3u << 18, 3u << 18);
    MODIFY_REG(GPIOC->MODER, 3u << 18, 2u << 18);
#endif
}

bool clock_rollover_test(void)
{
    const uint32_t primask = __get_PRIMASK();
    __disable_irq();
    // Force a real counter rollover in a short window before collecting timing samples.
    DWT->CYCCNT = 0xfffff000u;
    __DSB();
    const uint32_t start = cycle_counter_read();
    uint32_t end = start;
    for (uint32_t i = 0; i < 10000u && end >= start; ++i) {
        end = cycle_counter_read();
    }
    const uint32_t elapsed = cycle_counter_elapsed(start, end);
    const bool ok = end < start && elapsed >= (UINT32_MAX - start + 1u) && elapsed < 16384u;
    DWT->CYCCNT = 0u;
    __DSB();
    __set_PRIMASK(primask);
    return ok;
}

void clock_validation_report(uint32_t sequence, bool rollover_ok)
{
    const ClockSnapshot c = clock_snapshot();
    const uint32_t pwr = PWR->CR1;
    const uint32_t csr = PWR->CSR1;
    const uint32_t flash = FLASH->ACR;
    const uint32_t systick = SysTick->CTRL;
    const uint32_t load = SysTick->LOAD;
    printf("REGISTERS,rcc_cr=0x%08" PRIX32 ",rcc_pllcfgr=0x%08" PRIX32
           ",rcc_cfgr=0x%08" PRIX32 ",rcc_dckcfgr1=0x%08" PRIX32
           ",rcc_dckcfgr2=0x%08" PRIX32 ",pwr_cr1=0x%08" PRIX32
           ",pwr_csr1=0x%08" PRIX32 ",flash_acr=0x%08" PRIX32
           ",systick_ctrl=0x%08" PRIX32 ",systick_load=%" PRIu32
           ",scb_cpacr=0x%08" PRIX32 ",scb_ccr=0x%08" PRIX32
           ",dwt_ctrl=0x%08" PRIX32 ",demcr=0x%08" PRIX32
           ",dbgmcu_cr=0x%08" PRIX32 ",scb_scr=0x%08" PRIX32 "\r\n",
           c.cr, c.pll, c.cfgr, c.dck1, c.dck2, pwr, csr, flash, systick, load,
           SCB->CPACR, SCB->CCR, DWT->CTRL, CoreDebug->DEMCR, DBGMCU->CR, SCB->SCR);
    const uint32_t uart_sel = (c.dck2 >> 4) & 3u;
    const uint32_t uart_hz = uart_sel == 0u ? c.pclk1 :
        uart_sel == 1u ? c.sysclk : uart_sel == 2u ? HSI_VALUE : 32768u;
    printf("CLOCK,source=%s,configured_hz=%u,system_core_clock=%" PRIu32
           ",sysclk_hz=%" PRIu32 ",hclk_hz=%" PRIu32 ",pclk1_hz=%" PRIu32
           ",pclk2_hz=%" PRIu32 ",sws=%" PRIu32 ",pllsrc=%" PRIu32 ",pllm=%" PRIu32
           ",plln=%" PRIu32 ",pllp=%" PRIu32 ",pllq=%" PRIu32
           ",pll_input_hz=%" PRIu32 ",vco_hz=%" PRIu32
           ",hsirdy=%" PRIu32 ",pllrdy=%" PRIu32 ",ahb_div=%" PRIu32 ",apb1_div=%" PRIu32
           ",apb2_div=%" PRIu32 ",timpre=%" PRIu32 ",vos=%" PRIu32 ",oden=%" PRIu32 ",odrdy=%" PRIu32 ""
           ",odswen=%" PRIu32 ",odswrdy=%" PRIu32 ",flash_ws=%" PRIu32 ",systick_core=%" PRIu32 ",systick_reload=%" PRIu32
           ",usart3_sel=%" PRIu32 ",usart3_hz=%" PRIu32 "\r\n",
           c.sws == 0u ? "HSI" : c.sws == 1u ? "HSE" : "PLL",
           EXP000_CLOCK_MHZ * 1000000u, SystemCoreClock, c.sysclk, c.hclk,
           c.pclk1, c.pclk2, c.sws, (c.pll >> 22) & 1u, c.m, c.n, c.p, c.q,
           c.pll_input, c.vco, (c.cr >> 1) & 1u, (c.cr >> 25) & 1u,
           c.ahb_div, c.apb1_div, c.apb2_div, (c.dck1 >> 24) & 1u,
           (pwr >> 14) & 3u, (pwr >> 16) & 1u, (csr >> 16) & 1u,
           (pwr >> 17) & 1u, (csr >> 17) & 1u, flash & 15u,
           (systick >> 2) & 1u, load, uart_sel, uart_hz);
    const uint32_t psc = TIM2->PSC, arr = TIM2->ARR, ccr = TIM2->CCR1;
    const uint32_t cnt1 = TIM2->CNT;
    for (uint32_t i = 0; i < 32u; ++i) {
        __NOP();
    }
    const uint32_t cnt2 = TIM2->CNT;
    const uint32_t denominator = (psc + 1u) * (arr + 1u);
    printf("PWM,instance=TIM2,channel=1,gpio=PA0,af=1,mode=%s,timer_hz=%" PRIu32
           ",psc=%" PRIu32 ",arr=%" PRIu32 ",ccr=%" PRIu32
           ",expected_millihz=%" PRIu32 ",duty_permille=%" PRIu32
           ",cr1=0x%08" PRIX32 ",ccmr1=0x%08" PRIX32 ",ccer=0x%08" PRIX32
           ",dier=%" PRIu32 ",cnt1=%" PRIu32 ",cnt2=%" PRIu32 "\r\n",
           EXP000_PWM_FIXED ? "fixed" : "constant", c.timer, psc, arr, ccr,
           (uint32_t)((uint64_t)c.timer * 1000u / denominator),
           ccr * 1000u / (arr + 1u), TIM2->CR1, TIM2->CCMR1, TIM2->CCER,
           TIM2->DIER, cnt1, cnt2);
    printf("MCO,enabled=%u,divider=5,expected_hz=%" PRIu32
           ",gpio=PC9,af=0\r\n", EXP000_MCO2, EXP000_MCO2 ? c.sysclk / 5u : 0u);
    printf("HEALTH,sequence=%" PRIu32 ",uptime_ms=%" PRIu32
           ",rollover_ok=%u,hardfault_active=%u\r\n",
           sequence, board_tick_ms(), rollover_ok, (SCB->ICSR & 511u) == 3u);
}
