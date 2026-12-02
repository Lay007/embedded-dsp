# Architecture

[Русский](architecture_RU.md)

## Design principles

Separate mathematical specifications, portable DSP kernels, target adaptation, applications and evidence. Keep hardware dependencies out of the host reference path. Add directories when a real artifact needs them rather than committing empty scaffolding.

## Planned repository layout

| Path | Responsibility |
| --- | --- |
| models/ | MATLAB/Simulink and independent Python references |
| algorithms/ | Portable C/C++ DSP kernels and explicit numeric contracts |
| platforms/stm32f767zi/ | Board startup, linker, toolchain, HAL/LL, peripheral and measurement adapters |
| experiments/ | Reproducible experiments, configuration and reports |
| applications/ | End-to-end real-time examples |
| benchmarks/ | Repeatable timing and resource harnesses |
| tests/vectors/ | Versioned fixtures with format, provenance and checksums |
| tools/ | Host automation, conversion and report generation |

## Interfaces

A DSP kernel consumes explicitly typed sample buffers, parameters and state and produces output with documented scaling, rounding, overflow and aliasing rules. Target adapters own clocks, IRQs, DMA, cache maintenance and buffer lifecycle. The streaming layer owns deadlines, block scheduling and overrun accounting.

For Cortex-M7 DMA, verify memory accessibility for the specific DMA controller, cache-line alignment and coherency. Do not assume that DTCM is accessible to DMA. Keep DMA and CPU ownership explicit.

## Toolchain

Experiment 000 uses STM32CubeIDE for VS Code, an STM32 startup file and device headers, ARM GNU Toolchain, CMake/Ninja and ST-LINK/GDB. CMSIS-Core and CMSIS-DSP are pinned. See the [Experiment 000 build guide](../experiments/000_bringup/README.md). MATLAB is optional for ordinary builds and tests. Independent Python references and fixtures should suffice.

## Cross-project reuse

Use cpp-dsp-showcase for portable algorithm baselines when its API, dependencies and license fit. Use zynq-sdr-course for comparable FPGA experiments. Share versioned mathematical specifications and fixtures first; do not introduce a mandatory cross-repository dependency until justified.

Initial target: NUCLEO-F767ZI. Other platforms are future options, not supported hardware.
