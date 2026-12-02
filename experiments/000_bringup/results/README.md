# Experiment 000 results

[Русский](README_RU.md) · [Reproduce](../README.md) · [Measurement procedure](../clock-validation.md)

Both clock profiles run on the NUCLEO-F767ZI. Register checks, firmware execution and the 216 MHz stability test passed. The operator has now observed PWM on PA0 with a FNIRSI DSO-TC3. Absolute SYSCLK accuracy remains unresolved.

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
| PWM waveform observed externally | NOT TESTED | PASS, two photographs below |
| Absolute SYSCLK frequency validation | NOT TESTED | NOT TESTED, uncertainty unresolved |
| MCO2 measurement | NOT TESTED, disabled | NOT TESTED, disabled |

The configured 216 MHz profile uses HSI, PLL 16/432/2/9, voltage scale 1, OverDrive and seven Flash wait states. SWS confirms PLL selection. The board belongs to MB1137, with PCB revision pending. Silicon revision is Z. Under Reset with hardware reset at 950 kHz is the verified programming path. HotPlug is a known nonblocking limitation.

## Oscilloscope observations

The operator confirmed PA0 at CN10-29, GND at CN10-27 and the 216 MHz fixed-divider profile. TIM2_CH1 uses AF1, PSC=15, ARR=999 and CCR1=500. Expected PWM is 6.750 kHz with a 148.148 µs period and 50% duty.

| A · DC, display X1 | B · AC, display X10 |
| --- | --- |
| ![Retouched photo A, DC X1](figures/scope-dc-clean.png) | ![Retouched photo B, AC X10](figures/scope-ac-clean.png) |

These are presentation copies cleaned with imagegen. Their displayed numbers and acquisition settings were checked against the originals. The [original A](figures/scope-dc-original.png), [original B](figures/scope-ac-original.png) and [CSV transcription](external-measurements.csv) retain the measurement sources. [Image provenance and prompts](figures/provenance.json).

| Display reading | A | B |
| --- | ---: | ---: |
| Frequency | 6.849 kHz | 6.944 kHz |
| Period | 146 µs | 144 µs |
| Duty | 50.7% | 50.0% |
| Vpp | 3.67 V | 37.29 V |
| Vmax / Vmin | 3.43 / −0.24 V | 17.77 / −19.52 V |
| Vertical / horizontal scale | 1 V/div / 50 µs/div | 10 V/div / 50 µs/div |
| Probe hardware | No switch, attenuation unconfirmed | No switch, attenuation unconfirmed |
| Difference from nominal PWM | +99 Hz, +1.4667% | +194 Hz, +2.8741% |
| Frequency difference in ppm | +14,666.7 | +28,740.7 |

![Two oscilloscope readings compared with nominal PWM](figures/pwm-observations.png)

The acquisition settings differ, so the readings are kept separate. Photo A shows a logic-level waveform close to the board supply. In photo B, AC coupling removes the DC component and the display applies X10 scaling. The operator confirmed that the probe has no attenuation switch. X1 and X10 in these photos are instrument menu settings. The approximately tenfold displayed Vpp is consistent with the menu scaling change. The probe's fixed attenuation still needs identification.

For this clock tree, SYSCLK/TIM2=2 and (PSC+1)*(ARR+1)=16,000, so an external estimate would be `SYSCLK = f_PWM × 32,000`. The displayed frequencies give provisional estimates of 219.168 MHz and 222.208 MHz. The DSO-TC3 timebase accuracy is unknown, the probe's fixed attenuation is unconfirmed and there is one observation per setup. These estimates leave absolute CPU frequency and HSI accuracy open. [Calculation A](external-A.json) · [Calculation B](external-B.json).

## How the check works

```mermaid
flowchart LR
    H["HSI nominal 16 MHz"] --> P["PLL /16 x432 /2"]
    P --> C["SYSCLK and HCLK 216 MHz"]
    C --> B["APB1 /4 then timer x2"]
    B --> T["TIM2 108 MHz"]
    T --> D["PSC+1 = 16, ARR+1 = 1000"]
    D --> O["PA0 / CN10-29"]
    O --> S["DSO-TC3, GND CN10-27"]
```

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

Rebuild the chart from the CSV with the optional plotting dependency.

```powershell
python -m pip install -r experiments/000_bringup/requirements-plots.txt
python experiments/000_bringup/scripts/plot_external_measurements.py
python experiments/000_bringup/scripts/external_measurement.py --reports experiments/000_bringup/results/clock-216-fixed/reports.json --measurements experiments/000_bringup/results/external-measurements.csv --observation A --instrument FNIRSI-DSO-TC3 --output experiments/000_bringup/captures/external-A.json
```

Next, identify the fixed attenuation from the probe marking and select the matching display setting and take at least ten readings at unchanged DC settings. Record supply voltage, instrument firmware and display resolution. The [procedure](../clock-validation.md) gives the full connection and uncertainty method. The exact tinySA variant and direct inspection of the PCB-specific schematic are also pending.
