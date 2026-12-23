# Roadmap

[Русский](roadmap_RU.md)

All milestones below are planned unless linked evidence explicitly states otherwise.

| Milestone | Scope | Exit criteria |
| --- | --- | --- |
| M0 Project foundation | README, license, architecture, methodology, roadmap | Documentation in main; links validated |
| M1 Hardware foundation | NUCLEO-F767ZI build, UART, clock, DWT, timers, ADC/DMA | Reproducible flash, UART record, timing and DMA integrity report |
| M2 DSP foundation | DDS, FIR, IIR, FFT | Independent reference vectors, host tests and initial target benchmarks |
| M3 Numerical engineering | Float32, Q15, Q31 | Numeric contracts, error and saturation analysis |
| M4 Real-time audio | WM8960, INMP441 | Verified interfaces, streaming and overrun accounting |
| M5 Sensor processing | MPU6050, filtering and estimation | Reproducible dataset and reference comparison |
| M6 Optimization | Cache, memory placement, compiler and DSP instructions | Controlled benchmark matrix and resource reports |
| M7 Communications | Baseband modem experiments | Verified synthetic and target signal processing |
| M8 Cross-platform research | CPU, MCU, FPGA | Common fixtures, workload and comparable metrics |
| M9 Publications | Educational materials and papers | Reports based on validated results |

## Experiment state

Updated 2026-12-23. Details and raw data are in the linked reports.

| Experiment | Purpose | State and main result | Not shown |
| --- | --- | --- | --- |
| [000 bring-up](../experiments/000_bringup/results/README.md) | Trustworthy clock, UART, DWT and DSP instructions | PASS at nominal 16 and 216 MHz; 612 s without errors | Absolute clock accuracy; DWT and SysTick share one clock |
| [001 FIR](../experiments/001_fir/results/README.md) | Portable C and CMSIS-DSP float32 FIR against one reference | PASS; CMSIS-DSP needs about 5 times fewer cycles at 216 MHz. Repeated on 2026-12-23 in Experiment 005: the same medians and minima | Spread for other positions of SysTick; another board |
| [002 ADC and DMA](../experiments/002_adc_dma/results/README.md) | Streaming without loss, detection of overload | PASS; 600 s without a lost block, forced overload detected | External analog input, caches, worst-case time |
| [003 DAC to ADC loopback](../experiments/003_dac_adc/results/README.md) | Real changing input for the same FIR | PASS; 12,288 outputs match binary64, delay 15 samples, 12 kHz at -59.07 dB | Absolute analog accuracy |
| [003 oscilloscope study](../experiments/003_dac_adc/results/scope-study/final_report.md) | Effect of the DSO-TC3 on the loop | 20 of 20 runs PASS; residual RMS 4.19 to 4.35 dB higher with the probe | Mechanism; one ordered cycle only |
| [004 startup transient](../experiments/004_dac_adc_startup/pilot_results.md) | Origin of the first ADC sample of about 1630 for code 1024 | Four pilots done, main series of 60 sessions **blocked** | Physical cause |
| [005 bit-exact FIR](../experiments/005_bit_exact_fir/status.md) | One Q15 contract in C, C++, CMSIS-DSP and RTL | PASS on a PC, in emulation, in RTL simulation and [on the board](../experiments/005_bit_exact_fir/board_results.md): 0 Q15 mismatches; CMSIS Q15 134.5, dual-MAC 366.0, C Q15 1,004.1 cycles per sample at block 256 | Worst-case time, caches and Flash accelerator, other code placement, FPGA board |

The experiments build on each other. 001 uses the clock, UART and DWT checked in 000. 002 streams through the filter of 001. 003 replaces the constant input of 002 by the DAC. 004 uses the unchanged 003 image, so its records stay comparable. 005 takes the 001 image as its timing baseline and restores the 003 image afterwards.

### Confirmed, rejected and open

| Question | State |
| --- | --- |
| Does the filter compute correctly on real ADC data? | Confirmed. The reference uses the codes that the ADC delivered, so analog errors cannot hide or cause a mismatch |
| Does the oscilloscope change the measurement? | Confirmed for tip and ground together. Ground alone does not raise the residual. Probe load, capacitive coupling, interference and reference or supply effects are **not** separated |
| Did the loop return exactly to its initial state after the probe was removed? | No. The residual ended 0.56 to 0.69 dB below the start; unexplained |
| Is the early failure with the probe (residual RMS 33.3 to 33.9 against a limit of 32) an error of the filter? | No. The numerical check passed. The failed record and the limit stay unchanged |
| Does the first-sample excursion need a power cycle directly before it? | Rejected. It appeared after RESET with the supply on, 2 of 2. Each of these RESETs still followed a power cycle without an `R` in between, so a RESET after earlier acquisitions is **not tested** |
| Does it need the oscilloscope? | Rejected. It also appears with both scope contacts removed |
| Is it the DAC start, the first ADC conversion, the trigger and DMA order, or the supply? | Open. The step is always the first signal after a start, so signal and order are not separated either |
| Is `ready` sent after a power cycle? | Unknown. The virtual COM port returned after 7.6 and 9.7 s and `ready` was missed 2 of 2; after RESET it arrived 2 of 2. The likely explanation is loss in the USB path, not a silent firmware |
| Does Q15 make the FIR faster than float32? | Only with a suitable kernel, without caches: CMSIS-DSP 1.28 to 1.39 times faster, portable C 3 to 4 % slower |
| Is the dual-MAC kernel close to CMSIS-DSP Q15? | Rejected for the measured configuration: 2.4 to 2.7 times more cycles |
| Does reading the code from Flash limit the FIR kernels? | Open. The [line count](../experiments/005_bit_exact_fir/board_results.md#why-the-kernels-differ-so-much) fits all 34 series within 9.2 %, but no address was changed on purpose |
| Which rounding rule explains the differences between FIR implementations? | Confirmed: four rules, see the [Experiment 005 report](../experiments/005_bit_exact_fir/report.md) |

A power cycle and a RESET are different events: `reset_flags` were `0x0E000000` after power-on and `0x04000000` after RESET. Never replace one by the other in a record.

## Immediate priorities

1. **Experiment 005, after the board session.** Check the [board results](../experiments/005_bit_exact_fir/board_results.md) independently and decide about publishing the raw logs. Then plan a test of the Flash hypothesis: code placement, accelerator, caches, one factor at a time.
2. **Experiment 004.** Choose and qualify an [independent USART3 recorder](../experiments/004_dac_adc_startup/usart3_observation.md), check its load on the unpowered board, resolve the contradiction about SB5 and SB7, and freeze the delay between `ready` and `R`. Only then start the main series. Variants of the firmware need their own contract and approval.
3. **FIR on an FPGA board** with the same vectors: planned in [zynq-sdr-course](https://github.com/Lay007/zynq-sdr-course), needs a registered wrapper and closed setup and hold in a complete design. Items 2 and 3 do not depend on each other.
4. Further DSP work: FFT, other numerical formats, enabled caches, audio interfaces.

See [Issues](https://github.com/Lay007/embedded-dsp/issues) for actionable tasks. Scope and sequence may change with experimental evidence.
