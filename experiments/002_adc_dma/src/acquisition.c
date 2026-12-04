#include "acquisition.h"
#include "board.h"
#include "cycle_counter.h"
#include "stm32f7xx.h"
#include <string.h>

stream_ownership ownership;
acquisition_health acquisition;
static volatile bool running;
static struct {
    uint32_t before[8];
    volatile uint16_t samples[STREAM_SAMPLES];
    uint32_t after[8];
} dma_buffer __attribute__((section(".dma_buffers"), aligned(32)));

bool acquisition_guards(void)
{
    for (size_t n = 0; n < 8; ++n) {
        if (dma_buffer.before[n] != 0x767002a5u || dma_buffer.after[n] != 0x767002a5u) {
            return false;
        }
    }
    return true;
}

uint32_t acquisition_buffer_address(void)
{
    return (uint32_t)(uintptr_t)dma_buffer.samples;
}

bool acquisition_failed(void)
{
    return acquisition.dma_errors || acquisition.adc_overruns || acquisition.coalesced ||
        acquisition.irq_late || ownership.order_errors || !acquisition_guards();
}

static void halt_triggers(void)
{
    TIM2->CR1 &= ~TIM_CR1_CEN;
}

void ADC_IRQHandler(void)
{
    if (ADC1->SR & ADC_SR_OVR) {
        ++acquisition.adc_overruns;
        halt_triggers();
        ADC1->CR1 &= ~ADC_CR1_OVRIE;
        // Latch the failure; recovery requires a new, explicitly initialized phase.
    }
}

void DMA2_Stream0_IRQHandler(void)
{
    const uint32_t flags = DMA2->LISR & 0x3du;
    DMA2->LIFCR = flags;
    if (!running) {
        return;
    }
    if (flags & 0xdu) {
        ++acquisition.dma_errors;
        halt_triggers();
    }
    const uint32_t events = flags & 0x30u;
    if (!events) {
        return;
    }
    const uint32_t now = cycle_counter_read();
    if (events == 0x30u) {
        ++acquisition.coalesced;
        halt_triggers();
        return;
    }
    if (ownership.produced) {
        const uint32_t delta = now - acquisition.last_irq;
        if (delta > acquisition.max_irq_delta) { acquisition.max_irq_delta = delta; }
        if (delta >= 2u * STREAM_PERIOD_CYCLES) {
            ++acquisition.irq_late;
            halt_triggers();
        }
    }
    acquisition.last_irq = now;
    if (!stream_boundary(&ownership, events == 0x10u ? 0 : 1, now)) {
        halt_triggers();
    }
}

bool acquisition_init(void)
{
    const uint32_t address = acquisition_buffer_address();
    if (SystemCoreClock != STREAM_CORE_HZ || (SCB->CCR & (SCB_CCR_IC_Msk | SCB_CCR_DC_Msk)) ||
        address < 0x20020000u || address + sizeof(dma_buffer.samples) > 0x2007c000u || (address & 31u)) {
        return false;
    }
    RCC->AHB1ENR |= RCC_AHB1ENR_DMA2EN;
    RCC->APB2ENR |= RCC_APB2ENR_ADC1EN;
    RCC->APB1ENR |= RCC_APB1ENR_TIM2EN;
    (void)RCC->APB1ENR;
    RCC->AHB1RSTR |= RCC_AHB1RSTR_DMA2RST;
    RCC->AHB1RSTR &= ~RCC_AHB1RSTR_DMA2RST;
    RCC->APB2RSTR |= RCC_APB2RSTR_ADCRST;
    RCC->APB2RSTR &= ~RCC_APB2RSTR_ADCRST;
    RCC->APB1RSTR |= RCC_APB1RSTR_TIM2RST;
    RCC->APB1RSTR &= ~RCC_APB1RSTR_TIM2RST;
    // PCLK2 / 4 = 27 MHz; VREFINT is ADC1_IN17. No external GPIO is used.
    ADC->CCR = ADC_CCR_ADCPRE_0 | ADC_CCR_TSVREFE;
    ADC1->SMPR1 = 7u << 21;  // Channel 17: 480 acquisition cycles, about 17.78 us.
    ADC1->SQR1 = 0;
    ADC1->SQR2 = 0;
    ADC1->SQR3 = 17;
    // RM0410 table 98: TIM2_TRGO = EXTSEL 1011, rising edge.
    ADC1->CR2 = ADC_CR2_DMA | ADC_CR2_DDS | ADC_CR2_EXTEN_0 | (11u << ADC_CR2_EXTSEL_Pos);
    TIM2->PSC = 0;
    TIM2->ARR = 2249;  // TIM2 is 108 MHz: nominal 48 kHz updates.
    TIM2->EGR = TIM_EGR_UG;
    TIM2->CR2 = TIM_CR2_MMS_1;
    TIM2->SR = 0;
    NVIC_SetPriority(DMA2_Stream0_IRQn, 0);
    NVIC_SetPriority(ADC_IRQn, 0);
    NVIC_EnableIRQ(DMA2_Stream0_IRQn);
    NVIC_EnableIRQ(ADC_IRQn);
    const uint32_t started = board_tick_ms();
    while (board_tick_ms() - started < 2u) { __NOP(); }
    return true;
}

void acquisition_start(void)
{
    const uint32_t mask = __get_PRIMASK();
    __disable_irq();
    stream_reset(&ownership);
    memset(&acquisition, 0, sizeof(acquisition));
    for (size_t n = 0; n < 8; ++n) {
        dma_buffer.before[n] = dma_buffer.after[n] = 0x767002a5u;
    }
    ADC1->SR = 0;
    ADC1->CR1 = ADC_CR1_OVRIE;
    DMA2->LIFCR = 0x3du;
    DMA2_Stream0->PAR = (uint32_t)(uintptr_t)&ADC1->DR;
    DMA2_Stream0->M0AR = acquisition_buffer_address();
    DMA2_Stream0->NDTR = STREAM_SAMPLES;
    DMA2_Stream0->FCR = DMA_SxFCR_FEIE;
    DMA2_Stream0->CR = DMA_SxCR_MINC | DMA_SxCR_CIRC | DMA_SxCR_PSIZE_0 | DMA_SxCR_MSIZE_0 |
        DMA_SxCR_PL_1 | DMA_SxCR_TCIE | DMA_SxCR_HTIE | DMA_SxCR_TEIE | DMA_SxCR_DMEIE;
    __DMB();
    DMA2_Stream0->CR |= DMA_SxCR_EN;
    ADC1->CR2 |= ADC_CR2_DMA | ADC_CR2_ADON;
    running = true;
    __set_PRIMASK(mask);
    const uint32_t started = board_tick_ms();
    while (board_tick_ms() - started < 2u) { __NOP(); }
    TIM2->CNT = 0;
    TIM2->SR = 0;
    TIM2->CR1 = TIM_CR1_CEN;
}

void acquisition_stop(void)
{
    halt_triggers();
    const uint32_t start = board_tick_ms();
    while (board_tick_ms() - start < 1u) { __NOP(); }
    const uint32_t mask = __get_PRIMASK();
    __disable_irq();
    acquisition.stop_flags_before = DMA2->LISR & 0x3du;
    if (acquisition.stop_flags_before) {
        DMA2_Stream0_IRQHandler();
    }
    acquisition.stop_ndtr = DMA2_Stream0->NDTR;
    // EN clearing can set TCIF for an aborted, partial transfer. It is not a
    // completed half-buffer. Drain genuine events first, then suppress this IRQ.
    running = false;
    DMA2_Stream0->CR &= ~(DMA_SxCR_EN | DMA_SxCR_HTIE | DMA_SxCR_TCIE |
                         DMA_SxCR_TEIE | DMA_SxCR_DMEIE);
    while (DMA2_Stream0->CR & DMA_SxCR_EN) { __NOP(); }
    __DSB();
    acquisition.stop_flags_after = DMA2->LISR & 0x3du;
    DMA2->LIFCR = 0x3du;
    NVIC_ClearPendingIRQ(DMA2_Stream0_IRQn);
    ADC1->CR2 &= ~(ADC_CR2_ADON | ADC_CR2_DMA);
    __set_PRIMASK(mask);
}

bool acquisition_copy(uint16_t output[STREAM_BLOCK], uint32_t *sequence,
                      uint32_t *gap, uint32_t *completed_at)
{
    const uint32_t mask = __get_PRIMASK();
    __disable_irq();
    const uint32_t start = cycle_counter_read();
    int half = running ? stream_inactive_half(DMA2_Stream0->NDTR) :
        (ownership.ready & 1u ? 0 : 1);
    if (half < 0 || !(ownership.ready & (1u << half)) || (DMA2->LISR & 0x3du)) {
        __set_PRIMASK(mask);
        return false;
    }
    if (running && !stream_copy_window(start, ownership.completed_at[half],
                                       STREAM_PERIOD_CYCLES, STREAM_COPY_RESERVE_CYCLES)) {
        // Leave a stale half pending: the next genuine DMA boundary accounts
        // for its overwrite. Do not hide it by clearing readiness or its gap.
        const uint32_t candidate = ownership.sequence[half];
        if (candidate != acquisition.last_deferred) {
            ++acquisition.stale_deferred;
            acquisition.last_deferred = candidate;
        }
        __set_PRIMASK(mask);
        return false;
    }
    for (size_t n = 0; n < STREAM_BLOCK; ++n) {
        output[n] = dma_buffer.samples[(size_t)half * STREAM_BLOCK + n];
    }
    __DMB();
    if (running && (stream_inactive_half(DMA2_Stream0->NDTR) != half || (DMA2->LISR & 0x3du))) {
        ++acquisition.copy_rejects;
        __set_PRIMASK(mask);
        return false;
    }
    *completed_at = ownership.completed_at[half];
    const bool ok = stream_take(&ownership, (uint32_t)half, sequence, gap);
    const uint32_t cycles = cycle_counter_read() - start;
    if (cycles > acquisition.max_copy_cycles) { acquisition.max_copy_cycles = cycles; }
    __set_PRIMASK(mask);
    return ok;
}
