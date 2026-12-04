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

## Immediate priorities

The [Experiment 001 report](../experiments/001_fir/results/README.md) records the first FIR host/target comparison and DWT timings at 16 and 216 MHz. [Experiment 002](../experiments/002_adc_dma/results/README.md) validates internal ADC/DMA/FIR streaming and overload detection; audio-interface tests remain pending.

The dynamic-input check passed in [Experiment 003](../experiments/003_dac_adc/results/README.md): physical DAC/ADC loopback, complete-record numerical verification and response/delay checks on three finite captures. Its [engineering plan](../experiments/003_dac_adc/plan.md) preceded implementation; absolute analog calibration, enabled-cache tests and audio interfaces remain separate work.

P0: board bring-up and pinned toolchain; DWT timing; host FIR reference and tests; CMSIS-DSP target comparison after the timing harness is validated.

P1: ADC/DMA streaming; FFT and spectrum analysis; numerical formats; audio interfaces.

See [Issues](https://github.com/Lay007/embedded-dsp/issues) for actionable tasks. Scope and sequence may change with experimental evidence.
