# Embedded DSP

**From Mathematical Models to Real-Time Embedded Systems**

An open engineering project connecting digital signal processing theory, portable algorithms, embedded firmware, numerical verification, hardware measurements and reproducible performance evaluation.

[Русский](README_RU.md)

## Scope

- Mathematical models and independent numerical references.
- Portable C/C++ kernels and optimized CMSIS-DSP implementations.
- Real-time streaming, DMA, timers, memory architecture and scheduling.
- Reproducible comparisons of numerical accuracy, execution time, memory and latency.
- Practical audio and sensor applications, education and research.

The initial hardware target is the STM32 NUCLEO-F767ZI (Cortex-M7). Other MCU and embedded CPU platforms are future targets, not current support claims.

## Engineering workflow

```text
model -> golden vectors -> portable C/C++ -> target implementation
      -> numerical verification -> hardware measurements -> report
```

MATLAB/Simulink is useful for modeling; Python/NumPy/SciPy and committed fixtures should make ordinary verification possible without a MATLAB license.

## Start here

- [Architecture](docs/architecture.md)
- [Experiment methodology](docs/methodology.md)
- [Roadmap](docs/roadmap.md)
- [Contributing](CONTRIBUTING.md)
- [Issues](https://github.com/Lay007/embedded-dsp/issues)

## Related projects

- [cpp-dsp-showcase](https://github.com/Lay007/cpp-dsp-showcase): portable C++ kernels and host benchmarks.
- [zynq-sdr-course](https://github.com/Lay007/zynq-sdr-course): fixed-point, FPGA/HDL and SDR hardware verification.

Prefer shared specifications and versioned test vectors rather than duplicating algorithms without a clear reason.

## Status

Experiment 000 runs at nominal 16 and 216 MHz. Register checks, DSP smoke tests and a 612 s stability capture passed. An external PWM photograph provides a qualitative waveform check and an approximate frequency reading. Absolute clock accuracy was not assessed. [Experiment 000 guide](experiments/000_bringup/README.md).

Experiment 001 checks a float32 FIR against an independent reference. Portable C and CMSIS-DSP passed host tests and target runs at 16 and 216 MHz; raw DWT timings are recorded. [Experiment 001 results](experiments/001_fir/results/README.md).

Experiment 002 verified timer-triggered internal ADC sampling, circular DMA and FIR processing for over 600 host seconds without recorded block loss. Deliberate overload was detected and processing resumed. [Experiment 002 results](experiments/002_adc_dma/results/README.md).

Experiment 003 passed a physical DAC-to-ADC loopback with step, 1 kHz and two-tone inputs. All 12,288 FIR outputs matched an independent reference using the acquired ADC codes; response, delay and block integrity passed. [Experiment 003 results and figure](experiments/003_dac_adc/results/README.md).

The [DSO-TC3 study](experiments/003_dac_adc/results/scope-study/final_report.md) is complete. All 20 runs passed the original gates. Residual RMS rose by 4.19..4.35 dB with the probe relative to the initial control and fell below it after disconnection. The [audit](experiments/003_dac_adc/audit.md) confirms the calculations. The earlier separate failure remains on record. The causes of the increase and first-sample excursion remain open.

[Experiment 004](experiments/004_dac_adc_startup/README.md) has completed preliminary power/RESET logging with the existing firmware. Power-up ready was missed in both physical power pilots. Both hardware RESET pilots retained ready and reproduced ADC[0] = 1630 for DAC 1024 with CN1 connected. The [independent USART3 observation design](experiments/004_dac_adc_startup/usart3_observation.md) requires receiver and board-access qualification. The main 60-session series has not started, and the physical cause remains unresolved.

[Experiment 005](experiments/005_bit_exact_fir/README.md) checks one Q1.15 FIR contract in C, C++, CMSIS-DSP, emulated Cortex-M7 instructions and RTL simulation. The mismatches between implementations are explained by four rounding rules. On the board all Q15 outputs are bit-exact; CMSIS-DSP Q15 needs 134.5 cycles per sample at 216 MHz without caches. [Board results](experiments/005_bit_exact_fir/board_results.md). [Report](experiments/005_bit_exact_fir/report.md).

## Shared float32 and Q15 FIR verification

Place [cpp-dsp-showcase](https://github.com/Lay007/cpp-dsp-showcase/tree/cc8ef78e171dbe10abab724c673d65c0833166cf) beside this checkout. Run from the embedded-dsp root with Python 3, C11 and C++17 compilers (cc and c++ on Linux or an MSVC developer shell).

```sh
python tests/check_shared_fir.py ../cpp-dsp-showcase/verification/vectors/fir_q15 --cpp ../cpp-dsp-showcase --report fir-report.json
```

The runner builds the C streaming kernels and C++ batch convolutions in a temporary directory. It compares 117 full-convolution samples across seven cases at block sizes 1, 2, 5, 16 and 64. Each stream starts twice with cleared history and ends with M−1 zeros for M taps. Both implementations must agree sample by sample. The unclipped float32 result must also be within 1e-6 of the float64 CSV reference. Q1.15 uses an int64 accumulator, one rounding step with ties away from zero, and saturation to [−32768, 32767]. Every Q15 code must match exactly.

Omit `--cpp` and its path for C versus CSV only. The host adapter accepts at most 64 taps and 256 outputs per case. The JSON report records the case sizes and maximum errors on success. These checks do not measure CMSIS-DSP, target timing or hardware behavior.

## License

Project-owned code and documentation: [MIT](LICENSE). Third-party dependencies retain their own licenses.
