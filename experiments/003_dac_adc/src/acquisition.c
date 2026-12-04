#include "acquisition.h"
#include "board.h"
#include "cycle_counter.h"
#include "stm32f7xx.h"
#include <string.h>

_Static_assert(EXP003_BLOCK == STREAM_BLOCK && EXP003_SAMPLES == 4096, "Unexpected burst dimensions");
_Static_assert(EXP003_ADC_SAMPLE_CYCLES == 84, "Update ADC sampling register for a contract revision");
stream_ownership ownership;
loopback_health health;
uint32_t gpio_moder_before, gpio_pupdr_before;
static volatile bool accepting;
static volatile bool timer_running;
static struct {
    uint32_t adc_before[8];
    volatile uint16_t adc[STREAM_SAMPLES];
    uint32_t adc_after[8];
    uint32_t dac_before[8];
    uint16_t dac[EXP003_SAMPLES];
    uint32_t dac_after[8];
} buffers __attribute__((section(".dma_buffers"), aligned(32)));

uint32_t loopback_adc_address(void) { return (uint32_t)(uintptr_t)buffers.adc; }
uint32_t loopback_dac_address(void) { return (uint32_t)(uintptr_t)buffers.dac; }

bool loopback_guards(void)
{
    for (size_t n = 0; n < 8; ++n) {
        if (buffers.adc_before[n] != 0x767003a5u || buffers.adc_after[n] != 0x767003a5u ||
            buffers.dac_before[n] != 0x767003a5u || buffers.dac_after[n] != 0x767003a5u) { return false; }
    }
    return true;
}

static void halt(void) { TIM2->CR1 &= ~TIM_CR1_CEN; }

bool loopback_failed(void)
{
    return health.adc_overruns || health.adc_dma_errors || health.dac_underruns || health.dac_dma_errors ||
        health.coalesced || health.irq_late || health.copy_rejects || ownership.order_errors ||
        ownership.overwritten || ownership.gaps || health.stale_deferred || !loopback_guards();
}

void ADC_IRQHandler(void)
{
    if (ADC1->SR & ADC_SR_OVR) {
        ++health.adc_overruns; halt(); ADC1->CR1 &= ~ADC_CR1_OVRIE;
    }
}

void TIM6_DAC_IRQHandler(void)
{
    if (DAC->SR & DAC_SR_DMAUDR1) {
        ++health.dac_underruns; halt(); DAC->CR &= ~DAC_CR_DMAUDRIE1;
    }
}

void DMA1_Stream5_IRQHandler(void)
{
    const uint32_t flags = DMA1->HISR & 0xf40u;
    DMA1->HIFCR = flags;
    if (accepting && (flags & 0x340u)) { ++health.dac_dma_errors; halt(); }
}

void DMA2_Stream0_IRQHandler(void)
{
    const uint32_t flags = DMA2->LISR & 0x3du;
    DMA2->LIFCR = flags;
    if (!accepting) { return; }
    if (flags & 0xdu) { ++health.adc_dma_errors; halt(); }
    const uint32_t events = flags & 0x30u;
    if (!events) { return; }
    if (events == 0x30u) { ++health.coalesced; halt(); return; }
    const uint32_t now = cycle_counter_read();
    if (ownership.produced) {
        const uint32_t delta = now - health.last_irq;
        if (delta > health.max_irq_delta) { health.max_irq_delta = delta; }
        if (delta >= 2u * LOOPBACK_PERIOD_CYCLES) { ++health.irq_late; halt(); }
    }
    health.last_irq = now;
    if (!stream_boundary(&ownership, events == 0x10u ? 0 : 1, now)) { halt(); }
    // Stop on the last real ADC boundary, before processing/export can add samples.
    if (ownership.produced >= LOOPBACK_BLOCKS) { halt(); timer_running = false; }
}

bool loopback_init(void)
{
    const uint32_t adc = loopback_adc_address(), dac = loopback_dac_address();
    if (SystemCoreClock != EXP003_CORE_HZ || SCB->CCR & (SCB_CCR_IC_Msk | SCB_CCR_DC_Msk) ||
        (adc & 31u) || (dac & 31u) || adc < 0x20020000u ||
        dac + sizeof(buffers.dac) > 0x2007c000u) { return false; }
    RCC->AHB1ENR |= RCC_AHB1ENR_GPIOAEN | RCC_AHB1ENR_DMA1EN | RCC_AHB1ENR_DMA2EN;
    RCC->APB1ENR |= RCC_APB1ENR_DACEN | RCC_APB1ENR_TIM2EN;
    RCC->APB2ENR |= RCC_APB2ENR_ADC1EN;
    (void)RCC->APB2ENR;
    gpio_moder_before = GPIOA->MODER; gpio_pupdr_before = GPIOA->PUPDR;
    // Only the approved analog pins change; PA13/PA14 and all AF registers are untouched.
    MODIFY_REG(GPIOA->MODER, 3u | (3u << 8), 3u | (3u << 8));
    MODIFY_REG(GPIOA->PUPDR, 3u | (3u << 8), 0);
    RCC->AHB1RSTR |= RCC_AHB1RSTR_DMA1RST | RCC_AHB1RSTR_DMA2RST;
    RCC->AHB1RSTR &= ~(RCC_AHB1RSTR_DMA1RST | RCC_AHB1RSTR_DMA2RST);
    RCC->APB2RSTR |= RCC_APB2RSTR_ADCRST;
    RCC->APB2RSTR &= ~RCC_APB2RSTR_ADCRST;
    RCC->APB1RSTR |= RCC_APB1RSTR_DACRST | RCC_APB1RSTR_TIM2RST;
    RCC->APB1RSTR &= ~(RCC_APB1RSTR_DACRST | RCC_APB1RSTR_TIM2RST);
    ADC->CCR = ADC_CCR_ADCPRE_0;
    ADC1->SMPR1 = 0; ADC1->SMPR2 = ADC_SMPR2_SMP0_2;
    ADC1->SQR1 = 0; ADC1->SQR2 = 0; ADC1->SQR3 = 0;
    ADC1->CR2 = ADC_CR2_DMA | ADC_CR2_DDS | ADC_CR2_EXTEN_0 | (3u << ADC_CR2_EXTSEL_Pos);
    TIM2->PSC = 0; TIM2->ARR = EXP003_TIMER_PERIOD_TICKS - 1;
    TIM2->CCR2 = EXP003_ADC_COMPARE_TICKS;
    TIM2->CCMR1 = TIM_CCMR1_OC2M_1 | TIM_CCMR1_OC2M_2;
    TIM2->CCER = TIM_CCER_CC2E;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->CR2 = TIM_CR2_MMS_1; TIM2->SR = 0;
    NVIC_SetPriority(DMA2_Stream0_IRQn, 0); NVIC_SetPriority(ADC_IRQn, 0);
    NVIC_SetPriority(DMA1_Stream5_IRQn, 1); NVIC_SetPriority(TIM6_DAC_IRQn, 1);
    NVIC_EnableIRQ(DMA2_Stream0_IRQn); NVIC_EnableIRQ(ADC_IRQn);
    NVIC_EnableIRQ(DMA1_Stream5_IRQn); NVIC_EnableIRQ(TIM6_DAC_IRQn);
    return true;
}

void loopback_prepare(const stimulus_case *stimulus)
{
    stream_reset(&ownership); memset(&health, 0, sizeof(health));
    for (size_t n = 0; n < 8; ++n) {
        buffers.adc_before[n] = buffers.adc_after[n] = 0x767003a5u;
        buffers.dac_before[n] = buffers.dac_after[n] = 0x767003a5u;
    }
    for (uint32_t n = 0; n < stimulus->count; ++n) { buffers.dac[n] = stimulus->codes[(n + 1) % stimulus->count]; }
    ADC1->SR = 0; ADC1->CR1 = ADC_CR1_OVRIE;
    DAC->SR = DAC_SR_DMAUDR1;
    DAC->CR = (4u << DAC_CR_TSEL1_Pos) | DAC_CR_TEN1 | DAC_CR_DMAEN1 | DAC_CR_DMAUDRIE1;
    DAC->DHR12R1 = stimulus->codes[0];
    DMA2->LIFCR = 0x3du; DMA1->HIFCR = 0xf40u;
    DMA2_Stream0->PAR = (uint32_t)(uintptr_t)&ADC1->DR;
    DMA2_Stream0->M0AR = loopback_adc_address(); DMA2_Stream0->NDTR = STREAM_SAMPLES;
    DMA2_Stream0->FCR = DMA_SxFCR_FEIE;
    DMA2_Stream0->CR = DMA_SxCR_MINC | DMA_SxCR_CIRC | DMA_SxCR_PSIZE_0 | DMA_SxCR_MSIZE_0 |
        DMA_SxCR_PL_1 | DMA_SxCR_TCIE | DMA_SxCR_HTIE | DMA_SxCR_TEIE | DMA_SxCR_DMEIE;
    DMA1_Stream5->PAR = (uint32_t)(uintptr_t)&DAC->DHR12R1;
    DMA1_Stream5->M0AR = loopback_dac_address(); DMA1_Stream5->NDTR = stimulus->count;
    DMA1_Stream5->FCR = DMA_SxFCR_FEIE;
    DMA1_Stream5->CR = (7u << DMA_SxCR_CHSEL_Pos) | DMA_SxCR_DIR_0 | DMA_SxCR_MINC |
        DMA_SxCR_CIRC | DMA_SxCR_PSIZE_0 | DMA_SxCR_MSIZE_0 | DMA_SxCR_PL |
        DMA_SxCR_TEIE | DMA_SxCR_DMEIE;
    accepting = true; timer_running = false;
    __DMB(); DMA2_Stream0->CR |= DMA_SxCR_EN; DMA1_Stream5->CR |= DMA_SxCR_EN;
    ADC1->CR2 |= ADC_CR2_ADON | ADC_CR2_DMA; DAC->CR |= DAC_CR_EN1;
    const uint32_t start = board_tick_ms();
    while (board_tick_ms() - start < 2u) { __NOP(); }
    TIM2->CNT = TIM2->ARR; TIM2->SR = 0;
}

void loopback_start(void)
{
    // The first timer tick must update the DAC before the first ADC CC2 event.
    TIM2->CNT = TIM2->ARR;
    timer_running = true;
    TIM2->CR1 = TIM_CR1_CEN;
}

void loopback_stop(void)
{
    halt();
    const uint32_t start = cycle_counter_read();
    while (cycle_counter_read() - start < 21600u) { __NOP(); }
    const uint32_t mask = __get_PRIMASK(); __disable_irq();
    if (DMA2->LISR & 0x3du) { DMA2_Stream0_IRQHandler(); }
    if (DMA1->HISR & 0x340u) { DMA1_Stream5_IRQHandler(); }
    health.adc_stop_ndtr = DMA2_Stream0->NDTR; health.dac_stop_ndtr = DMA1_Stream5->NDTR;
    accepting = false; timer_running = false;
    DMA2_Stream0->CR &= ~(DMA_SxCR_EN | DMA_SxCR_HTIE | DMA_SxCR_TCIE | DMA_SxCR_TEIE | DMA_SxCR_DMEIE);
    DMA1_Stream5->CR &= ~(DMA_SxCR_EN | DMA_SxCR_TEIE | DMA_SxCR_DMEIE);
    while ((DMA2_Stream0->CR | DMA1_Stream5->CR) & DMA_SxCR_EN) { __NOP(); }
    __DSB();
    health.adc_stop_flags = DMA2->LISR & 0x3du; health.dac_stop_flags = DMA1->HISR & 0xf40u;
    DMA2->LIFCR = 0x3du; DMA1->HIFCR = 0xf40u;
    NVIC_ClearPendingIRQ(DMA2_Stream0_IRQn); NVIC_ClearPendingIRQ(DMA1_Stream5_IRQn);
    ADC1->CR2 &= ~(ADC_CR2_ADON | ADC_CR2_DMA);
    DAC->CR &= ~(DAC_CR_EN1 | DAC_CR_DMAEN1 | DAC_CR_DMAUDRIE1);
    __set_PRIMASK(mask);
}

bool loopback_copy(uint16_t output[STREAM_BLOCK], uint32_t *sequence, uint32_t *completed_at)
{
    const uint32_t mask = __get_PRIMASK(); __disable_irq();
    const uint32_t start = cycle_counter_read();
    const int half = timer_running ? stream_inactive_half(DMA2_Stream0->NDTR) :
        (ownership.ready & 1u ? 0 : 1);
    if (half < 0 || !(ownership.ready & (1u << half)) || DMA2->LISR & 0x3du) {
        __set_PRIMASK(mask); return false;
    }
    if (timer_running && !stream_copy_window(start, ownership.completed_at[half],
                                             LOOPBACK_PERIOD_CYCLES, LOOPBACK_RESERVE_CYCLES)) {
        if (health.last_deferred != ownership.sequence[half]) {
            ++health.stale_deferred; health.last_deferred = ownership.sequence[half];
        }
        __set_PRIMASK(mask); return false;
    }
    for (size_t n = 0; n < STREAM_BLOCK; ++n) { output[n] = buffers.adc[(size_t)half * STREAM_BLOCK + n]; }
    __DMB();
    if (timer_running && (stream_inactive_half(DMA2_Stream0->NDTR) != half || DMA2->LISR & 0x3du)) {
        ++health.copy_rejects; __set_PRIMASK(mask); return false;
    }
    uint32_t gap;
    *completed_at = ownership.completed_at[half];
    const bool ok = stream_take(&ownership, (uint32_t)half, sequence, &gap);
    const uint32_t cycles = cycle_counter_read() - start;
    if (cycles > health.max_copy_cycles) { health.max_copy_cycles = cycles; }
    __set_PRIMASK(mask); return ok;
}
