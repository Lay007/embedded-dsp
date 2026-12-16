# Review of the existing startup sequence

[Русский](sequence_review_RU.md) · [Plan](plan.md)

This is a source review at base 5df8dd2. No target instrumentation was added.

1. main reads RCC reset flags once and clears them, initializes clocks, GPIO/UART, DWT and telemetry, calls loopback_init and prepares the FIR coefficient order. It sends one ready frame with experiment 3 and setup status, waits for the TX ring and USART transmission complete, then waits for R.
2. loopback_init enables peripheral clocks, changes only PA4/PA0 analog modes, resets DMA1/DMA2, ADC, DAC and TIM2. It programs ADC prescaler and sample time, channel 0, external trigger configuration, TIM2 period/compare and IRQ priorities. ADC/DAC are not started by ready.
3. Each R emits begin then visits step, tone_1k and two_tone in that order. Each case resets FIR state. loopback_prepare resets accounting/guards, rotates the DAC table by one position and preloads the first code in DHR. DMA2 Stream0 receives ADC into a circular 128-word buffer. DMA1 Stream5 feeds DAC. Both streams are enabled before ADC ADON/DMA and DAC EN1.
4. prepare waits for two board tick increments. run_case then transmits case_begin and waits for the UART transmission to finish. The wait in prepare alone does not determine DAC-enable to TIM2-start latency.
5. loopback_start sets CNT to ARR and enables TIM2. The intended order is update/TRGO for DAC before CC2 for ADC. ARR=2249 and CCR2=864 are the frozen settings. A source review cannot measure the actual analog output at that first conversion.
6. The last ADC block interrupt stops the timer. Main copies the final block, performs FIR, calls loopback_stop, drains pending flags, disables streams, ADC and DAC, and exports the complete record. Next case reuses that path. The final end frame leaves the target idle waiting for R.

The shared telemetry code uses USART3. ST-LINK VCP availability is a separate host/USB path with no readiness acknowledgment in the target protocol. Existing capture_live clears its input buffer and can wait for a new ready after RESET. repeat_scope opens a port and immediately sends R. Neither records port enumeration or proves a ready frame was visible following a power event. The new observer retains pre-arm bytes and keeps the handle open across readiness and commands.

DSO-TC3 evidence shows first-step ADC values 1627/1665/1673/1636 in the four first runs, and no similar excursion in later runs. These observations motivate event logging. A ready frame contains no target time and no reset sequence identifier. Repeated reset_flags in begin cannot identify successive R commands. Startup analog timing and the physical cause remain unmeasured.
