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

## Optional host check with shared FIR vectors

Place [cpp-dsp-showcase](https://github.com/Lay007/cpp-dsp-showcase/tree/e584fae/verification/vectors/fir_q15) alongside this checkout. From the repository root, use Python 3 and a C11 compiler (cc or an MSVC developer shell).

```sh
python tests/check_shared_fir.py ../cpp-dsp-showcase/verification/vectors/fir_q15
```

The test runs the portable float32 kernel with blocks of 1, 2 and 5 samples. It appends one fewer zero than the tap count to include the convolution tail. Each output must match the float64 reference within 1e-6 absolute error. This host check excludes Q15 saturation, CMSIS-DSP and board timing.

## License

Project-owned code and documentation: [MIT](LICENSE). Third-party dependencies retain their own licenses.
