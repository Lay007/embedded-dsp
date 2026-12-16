# Experiment 003 results

[Русский](README_RU.md) · [Plan and acceptance](../plan.md) · [Reproduction](../README.md)

**TARGET PASS.** The first physical run completed the step, 1 kHz and two-tone cases: 64 sequential blocks and 4096 ADC/FIR pairs each, 12,288 pairs in total. Every output passed an independent binary64 convolution of the recorded ADC codes. All registered ADC/DAC/DMA errors, lost/overwritten blocks, sequence errors, guard failures, stale-block deferrals, telemetry drops and service-deadline misses were zero. No failed target attempt preceded this run.

## Setup and provenance

The PASS above applies to the first baseline capture. A later repeat with the DSO-TC3 connection reported by the operator was rejected by the unchanged source-structure gate; see [scope-connected repeat](#scope-connected-repeat).

The later [controlled DSO-TC3 study](scope-study/README.md) completed five repetitions each without a probe, with ground only, with a battery-powered probe and after disconnecting it. See the [final A/B/C/A2 report](scope-study/final_report.md) for power/PSD and recovery limits. Those captures retain separate configuration, acceptance and diagnostic evidence; the historical rejected repeat below remains FAIL.

NUCLEO-F767ZI / MB1137, silicon Rev Z (`0x451`, revision `0x1001`); PCB revision unknown. Nominal 216 MHz core, 48 kHz sampling, FPU on, caches off, 31-tap CMSIS-DSP FIR, block 64. The operator confirmed the installed **ST Zio CN7-17 / D24 (PA4) → CN10-29 / D32 (PA0)** jumper. These access the same MCU signals as the plan's CN11 pins; firmware and frozen acceptance remained unchanged. [UM1974 table 19](https://www.st.com/resource/en/user_manual/dm00244518-stm32-nucleo-144-boards-mb1137-stmicroelectronics.pdf#page=63).

Firmware source: `2c6f154afcb08bfaa203672faa3a385fe5bd5f52`, clean worktree at capture. GNU Arm 15.3.1, `-O2`, no fast-math/FMA contraction/LTO. Approved programming and verification passed through Under Reset / hardware reset / 950 kHz with ST-LINK V2J49M36. [Programming log](hardware/programmer.txt) excludes the probe serial number. [Execution metadata](hardware/execution.json), [raw record](hardware/uart.ndjson), [summary](hardware/summary.json) and [capture-time source/build manifest](hardware/manifest.json) retain the evidence. ELF SHA-256: `d849b656f3a887c4e16657be21e973b83c9126e7674a15e6af63c4a8f3a7fda8`.

## Numerical response

| Case | Maximum absolute FIR error | Response relative to recorded ADC input |
| --- | ---: | --- |
| Step | 2.23e-7 | Input edge 1024, output half-step 1039; delay 15 samples |
| 1 kHz | 2.32e-7 | Gain 1.00369; phase delay 14.9999 samples |
| 1 + 12 kHz | 1.90e-7 | 1 kHz gain 1.00379, delay 14.9991; 12 kHz gain 0.00111346 (-59.07 dB) |

The frozen coefficient model gives gains 1.003675 at 1 kHz and 0.00108998 (-59.25 dB) at 12 kHz, with 15-sample delay at 1 kHz. Measured results satisfy the original 0.9..1.1 passband ratio, ≤0.01 stopband ratio and delay limits. Fifteen samples correspond to nominal 312.5 µs of FIR delay, not total acquisition/block/export latency.

All source-fit lags were zero. Fitted source-to-ADC gain was 1.00275..1.00335, offset -5.52..-4.39 codes, RMS residual 17.10..19.48 codes; all met the gross wiring/structure gate. The residual's cause was not isolated and it is not an ENOB or calibrated noise measurement.

![Measured step response and two-tone spectrum](figures/loopback.png)

The figure uses actual ADC input and MCU output. The spectrum is a rectangular 3072-point DFT of samples 1024..4095; nominal tones fall on bins. Finite-record leakage and the captured input variation remain present. Normalized codes and nominal frequency axes do not imply voltage/frequency calibration or an SNR measurement. [SVG](figures/loopback.svg) · [Plot script](../scripts/plot_loopback.py) · [Plot provenance](figures/provenance.json).

## Observed processing time

Cycles for copy, normalization, FIR and finite-value checks with interrupts enabled, 64 observations per case. These are not isolated kernel timings.

| Case | Min | Median | p95 | p99 / max | Maximum ISR-to-completion interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Step | 18,375 | 18,590 | 19,180 | 19,182 | 19,817 |
| 1 kHz | 18,375 | 18,589 | 18,592 | 19,181 | 19,754 |
| Two tones | 18,375 | 18,599 | 19,166 | 19,166 | 19,833 |

Nearest-rank p99 equals the maximum for 64 observations. The largest service interval, 19,833 cycles (nominal 91.82 µs), stayed below 288,000 cycles per block (1333.33 µs). Acquisition took 85/86/85 MCU milliseconds; UART export followed the stop. Each case ended with exactly 64 produced/claimed/processed blocks and `adc_stop_ndtr=128`. Informational stop-induced DMA flags remain in the raw record; they did not create extra acquired blocks.

The built ELF contains text/data/BSS of 20,304 / 8 / 47,856 bytes, including DMA storage and linker heap/stack reservation. `.dma_buffers` starts at `0x20029380`; aligned ADC and DAC data start at `0x200293A0` and `0x200294E0` in SRAM1. Stack high-water usage was not measured.

## Scope-connected repeat

After the operator reported completing the scope setup, UART `R` repeated the same three bursts without a Flash change. The [full raw capture](scope-01-rejected/uart.ndjson), [diagnostic breakdown](scope-01-rejected/diagnostic.json) and [source/build manifest](scope-01-rejected/manifest.json) are retained as **TARGET FAIL**. Each case produced 4096 pairs with zero acquisition/accounting errors; all 12,288 FIR outputs passed numerical comparison (maximum absolute error 2.21e-7, rounded upward).

| Case | Source-fit RMS residual, codes | Frozen maximum |
| --- | ---: | ---: |
| Step | 33.66 | 32 |
| 1 kHz | 33.34 | 32 |
| Two tones | 33.91 | 32 |

All fitted source lags were zero and gains/offsets remained within bounds. The repeat nevertheless fails the fixed RMS criterion; it is not substituted for the accepted baseline. Probe/ground coupling or a changed bench condition are hypotheses, not established causes. No threshold or firmware was changed. At the time of this repeat no physical control comparison had been performed; the later controlled study has not yet isolated the cause.

**EXTERNAL observation: NOT TESTED**, pending a scope image. The proposed connection was tip on D24/CN7-17 and ground on CN10-27, retaining the D24→D32 loopback. Requested initial settings were DC, ×1, 1 V/div, 200 µs/div, Single, rising edge. For this historical repeat, actual screen settings and whether the instrument used battery or USB power remain unconfirmed. Later operator-confirmed settings belong to the separate controlled study, not this old record. The scope observes the DAC/ADC node; FIR output is retained in RAM, not driven to another pin. Comparisons with/without the probe retain separate captures and unchanged criteria.

## Verification and limits

Frozen hashes, seven analyzer tests on Windows and WSL, Ruff, the ARM build, offline replay of the retained TARGET record and documentation checks passed. The plot was visually inspected. [MODEL data](model/summary.json) remains separately labelled; its timing fields are synthetic, and it is not target evidence. Remote GitHub Actions was not run in this session.

This is one finite dynamic loopback run, complementing Experiment 002's long-stream evidence. Shared clocks/references do not establish absolute frequency/amplitude accuracy. Analog settling, ENOB/THD/SNR, anti-aliasing, enabled caches, audio output and hard WCET remain unverified. After the run the firmware waits for `R` at nominal 216 MHz with acquisition stopped and DAC disabled. Disconnect power before moving the jumper.
