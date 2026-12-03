# Experiment 000 results

[Русский](README_RU.md) · [Reproduce](../README.md) · [Measurement procedure](../clock-validation.md)

Both clock profiles run on the NUCLEO-F767ZI. Register checks, firmware execution and the 216 MHz stability test passed. The FNIRSI DSO-TC3 observation confirms PWM on PA0 and its approximate frequency. Absolute SYSCLK accuracy was not assessed and is not an acceptance criterion for this bring-up.

## What is confirmed

| Check | 16 MHz profile | 216 MHz profile |
| --- | --- | --- |
| Register-derived SYSCLK / HCLK | PASS, 16 / 16 MHz | PASS, 216 / 216 MHz |
| APB1 / TIM2 clock | PASS, 16 / 16 MHz | PASS, 54 / 108 MHz |
| Flash write, verify, GDB main breakpoint | PASS | PASS |
| UART, GPIO register changes, DSP float32 and Q15 | PASS | PASS |
| DWT counter rollover | PASS | PASS |
| FPU / I-Cache / D-Cache state | Enabled / disabled / disabled | Enabled / disabled / disabled |
| Stability capture | PASS, 13 reports / 14 s | PASS, 622 reports / 612 s |
| PWM waveform observed externally | NOT TESTED | PASS, photograph below |
| Absolute SYSCLK frequency accuracy | NOT ASSESSED, outside bring-up acceptance | NOT ASSESSED, outside bring-up acceptance |
| MCO2 measurement | NOT TESTED, disabled | NOT TESTED, disabled |

The configured 216 MHz profile uses HSI, PLL 16/432/2/9, voltage scale 1, OverDrive and seven Flash wait states. SWS confirms PLL selection. The board belongs to MB1137, with PCB revision pending. Silicon revision is Z. Under Reset with hardware reset at 950 kHz is the verified programming path. HotPlug is a known nonblocking limitation.

## Oscilloscope observations

The operator confirmed PA0 at CN10-29, GND at CN10-27 and the 216 MHz fixed-divider profile. TIM2_CH1 uses AF1, PSC=15, ARR=999 and CCR1=500. Expected PWM is 6.750 kHz with a 148.148 µs period and 50% duty.

![PWM on PA0, DC coupling and display X1](figures/scope-dc-clean.png)

The photograph is a presentation copy cleaned with imagegen. Its displayed numbers and acquisition settings were checked against the [original](figures/scope-dc-original.png). The [CSV transcription](external-measurements.csv) retains both original observations. [Image provenance and editing prompt](figures/provenance.json).

| Display reading | Value |
| --- | ---: |
| Frequency | 6.849 kHz |
| Period | 146 µs |
| Duty | 50.7% |
| Vpp | 3.67 V |
| Vmax / Vmin | 3.43 / −0.24 V |
| Vertical / horizontal scale | 1 V/div / 50 µs/div |

The photograph confirms a PWM waveform at the selected output and gives an approximate frequency reading. The operator considers an error of about 5% plausible for this instrument. This is a working assumption, not a verified specification, uncertainty bound or pass threshold. The observation is used as a qualitative bring-up check; the difference from nominal is not attributed to HSI. X1 is an instrument menu setting; the probe has no attenuation switch and its fixed attenuation remains unconfirmed.

## How the check works

At 16 MHz APB1 has no divider and TIM2 receives 16 MHz. With fixed PWM dividers the output therefore changes from 1 kHz to 6.75 kHz. The timer ratio is 6.75 while the CPU ratio is 13.5. Constant-frequency mode changes PSC to 107 at 216 MHz and keeps PWM at 1 kHz.

DWT and SysTick use the core clock. Their agreement checks the measurement infrastructure relative to that clock. In the fixed-divider builds, independent 32 ms measurements gave the following results.

| DWT result | 16 MHz | 216 MHz |
| --- | ---: | ---: |
| Samples | 13 | 622 |
| Expected cycles | 512,000 | 6,912,000 |
| Mean / minimum / maximum | 511,985 | 6,911,911 |
| Sample standard deviation | 0 | 0 |
| Signed error | −15 cycles, −0.00293% | −89 cycles, −0.00129% |

No UART sequence gaps, unexpected resets, parameter changes or DSP failures were detected in the 612 s run. GPIO toggling and timer counter progress were checked in GDB. Optical LED observation remains NOT TESTED.

## Evidence and reproduction

The [earlier records](history.md) retain the audit, tool versions, build sizes, DWT statistics for all four variants and command history. Each capture folder contains raw UART, decoded registers, JSON/CSV, a summary and source/build hashes.

- [16 MHz constant](clock-16-constant/summary.json) · [16 MHz fixed](clock-16-fixed/summary.json)
- [216 MHz constant](clock-216-constant/summary.json) · [216 MHz fixed stability](clock-216-fixed/summary.json)
- [16 MHz GDB](clock-16-fixed/gdb.txt) · [216 MHz GDB](clock-216-fixed/gdb.txt)

Windows and WSL builds passed. Local parser tests, Ruff, JSON Schema validation of all 662 protocol 2 reports and documentation checks passed. The capture manifests retain the base Git commit and dirty-tree status from the time of testing.

Further oscilloscope observations are optional for this bring-up. Identify the probe's fixed attenuation before interpreting voltage readings. A separate assessment of absolute clock accuracy would require an independent frequency reference with known uncertainty. The [procedure](../clock-validation.md) describes further measurements. The exact tinySA variant and direct inspection of the PCB-specific schematic are also pending.
