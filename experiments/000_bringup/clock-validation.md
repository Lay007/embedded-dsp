# Clock validation and external measurement

[Русский](clock-validation_RU.md) · [Observed results](results/README.md)

## Clock audit

Both profiles use nominal 16 MHz HSI. The 216 MHz build uses PLLM=16, PLLN=432, PLLP=2 and PLLQ=9. PLL input is 1 MHz, VCO is 432 MHz, PLLP output is 216 MHz and PLLQ output is 48 MHz. PLL readiness and SWS are checked before reporting success. HCLK uses SYSCLK/1, APB1 uses HCLK/4 and APB2 HCLK/2. Voltage scale 1 and both OverDrive readiness bits are required at 216 MHz, with seven Flash wait states at the observed supply around 3.21 V. At 16 MHz PLL is inactive and Flash latency is zero. This follows the clock and supply constraints in DS11532 and RM0410. [STM32F767 datasheet](https://www.st.com/resource/en/datasheet/stm32f767bi.pdf) · [RM0410](https://www.st.com/resource/en/reference_manual/rm0410-stm32f76xxx-and-stm32f77xxx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf).

The official NUCLEO example uses an 8 MHz HSE bypass source. Its PLL input and VCO frequencies and high-speed bus dividers agree with this HSI implementation. The experiment uses the internal oscillator to avoid a dependency on the ST-LINK clock output. SystemCoreClockUpdate runs after switching clocks. SysTick uses HCLK with LOAD=HCLK/1000-1. USART3 selects PCLK1. [ST PWM example](https://github.com/STMicroelectronics/STM32CubeF7/blob/master/Projects/STM32F767ZI-Nucleo/Examples_LL/TIM/TIM_PWMOutput/Src/main.c).

ES0334 Rev 9 identifies Rev Z as REV_ID=0x1001. The reviewed timer limitations concern cascaded one-pulse, rapid compare changes, external reset/clear and TIM12 XOR. This experiment uses free-running edge-aligned TIM2 PWM1 with fixed compare values and no slave mode. The DTCM read-in-Sleep limitation is listed for Rev A. Cache state remains recorded for interpretation of CPU timing. [ES0334](https://www.st.com/resource/en/errata_sheet/es0334-stm32f76xxx-and-stm32f77xxx-device-errata-stmicroelectronics.pdf).

The board is MB1137, with PCB revision pending. UM1974 confirms PA0 on CN10-29 via SB179 and B1 on PC13 with SB173 ON/SB180 OFF. The operator agreed this routing. Physical bridge and load checks precede probing. PA0 is reserved for this experiment, including future ADC or audio wiring. MCO2 optionally reserves PC9, also used by SDMMC. The schematic ZIP linked by ST timed out in this session, so its revision-specific nets await direct inspection. [UM1974 tables 12, 19 and 21](https://www.st.com/resource/en/user_manual/dm00244518-stm32-nucleo-144-boards-mb1137-stmicroelectronics.pdf) · [ST schematic pack](https://www.st.com/resource/en/schematic_pack/nucleo_144pins_sch.zip).

## Build and report format

From the firmware directory, configure each binary directory with the appropriate Debug or Debug-216 preset. Use the toolchain environment from the main guide. The locally generated project-description.json contains a machine-specific absolute path and is excluded from Git. CMake builds use the committed CMake inputs.

```powershell
cmake --preset Debug -B build/clock-16-constant -DEXP000_PWM_MODE=constant
cmake --build build/clock-16-constant
cmake --preset Debug-216 -B build/clock-216-fixed -DEXP000_PWM_MODE=fixed
cmake --build build/clock-216-fixed
```

Mode `constant` is the default. Select `fixed` for identical divisors. Build the other two combinations the same way. MCO2 is controlled by `-DEXP000_MCO2=ON` and defaults to OFF. PWM uses TIM2_CH1, PA0 AF1, push-pull, ARR=999 and CCR1=500. TIM2 owns edge generation, with DIER=0 and no interrupt handler. The shared GPIOA fields for PA13 and PA14 are preserved.

TIMPRE=0 means a timer uses PCLK directly at APB divide-by-one, or 2*PCLK for other APB dividers. TIMPRE=1 instead uses HCLK for APB divisors up to four, otherwise 4*PCLK. Firmware and host decoder implement both rules. The expected profile is TIMPRE=0. Thus the timer clock ratio is 108/16=6.75, while CPU clocks have ratio 216/16=13.5.

| PWM mode | CPU profile | Timer clock | PSC | ARR | CCR1 | Expected frequency | Expected period |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| constant | 16 MHz | 16 MHz | 15 | 999 | 500 | 1 kHz | 1 ms |
| constant | 216 MHz | 108 MHz | 107 | 999 | 500 | 1 kHz | 1 ms |
| fixed | 16 MHz | 16 MHz | 15 | 999 | 500 | 1 kHz | 1 ms |
| fixed | 216 MHz | 108 MHz | 15 | 999 | 500 | 6.75 kHz | 148.148 µs |

The [decoded report schema](report-v2.schema.json) describes protocol 2. Protocol 2 adds REGISTERS, CLOCK, PWM, MCO and HEALTH between DIAG and DSP. Integer units include PWM millihertz and duty permille. CLOCK distinguishes the requested configuration from register-derived values. The decoder independently checks SWS, dividers, readiness, voltage scaling, Flash, SysTick, FPU and cache state. Frequencies use the nominal source, so external estimates are stored separately. HSE fallback decoding assumes nominal 8 MHz and the validator rejects HSE for these profiles.

HEALTH adds sequence, uptime and a startup rollover test. DWT is set near UINT32_MAX with interrupts masked for a short bounded test. Its observed transition through zero is checked with unsigned elapsed arithmetic. The counter is then cleared before ordinary timing. Each report reruns DSP and the 32 ms DWT check. SysTick interrupts remain enabled for ordinary measurements. Raw overhead counts remain in TIMING. SysTick and DWT share the CPU clock.

The parser retains support for the earlier unversioned logs, which repeat startup samples. New captures contain independent per-report samples. A preliminary rollover check incorrectly assumed 4096 cycles remained after the first read. It was corrected to use the observed start value before collecting accepted evidence.

From the repository root, capture a long test and retain its UART, JSON and CSV outputs.

```powershell
python experiments/000_bringup/scripts/monitor.py --clock 216 --duration 612 --minimum-span 600 --output experiments/000_bringup/captures/stability-216-fixed
python -m unittest discover -s experiments/000_bringup/scripts -v
python tools/check_docs.py
```

The monitor rejects decode errors, sequence gaps, uptime resets and parameter changes. Silence or a fault that stops UART causes inadequate coverage. A passing run records UART-observed stability. GPIO and timer counters can also be inspected with GDB, while physical PWM output requires a probe.

## FNIRSI DSO-TC3 procedure

The [report](results/README.md) includes the first external PWM photograph, taken with DC coupling and display X1. Both original observations are retained in the measurement records. DSO-TC3 is used for a qualitative waveform check and an approximate frequency reading. The operator considers an error of about 5% plausible; this is a working assumption, not a documented uncertainty bound or pass threshold. Additional readings and an absolute clock accuracy assessment are optional follow-up work. Before further connections, check external modules WM8960, INMP441 and MPU6050 and remove any connection loading PA0. With power disconnected, verify the standard PA0 routing and identify pin 1 before counting contacts.

Connect the oscilloscope ground clip to CN10-27 GND and probe tip to CN10-29 D32/PA0. Use the oscilloscope input, a high-impedance probe and DC coupling. Start with a 1× probe and matching attenuation setting, 1 V/div, rising-edge trigger around 1.5 V and Normal or Auto trigger. Expect roughly 0–3.3 V, around 3.3 Vpp under a light load and 50% duty. Actual amplitude depends on supply, load and probe.

Use 200 µs/div for 1 kHz, or 20 µs/div for 6.75 kHz. First confirm a stable waveform, then record frequency, period, duty, Vpp, supply voltage, profile, PWM mode, probe attenuation, timebase and instrument firmware version. Take at least ten readings spaced by a few seconds after temperature settles. Record display resolution and keep any screenshots locally or supply them with the readings.

The manufacturer's page specifies 500 kHz bandwidth, 10 MSa/s and 1 MΩ input for DSO-TC3. Those limits suit these PWM fundamentals. A traceable timebase accuracy bound was unavailable in the retrieved documentation, so measurement uncertainty remains UNKNOWN. Repeated readings estimate repeatability and cannot establish the timebase's systematic error. [FNIRSI specifications](https://www.fnirsi.com/products/dso-tc3).

For a separate quantitative assessment with an independent frequency reference of known uncertainty, use the matching UART report to convert measured PWM frequency to SYSCLK. Let D=(PSC+1)*(ARR+1). Then f_timer_est=f_pwm_measured*D. The inferred SYSCLK is f_timer_est*(register-derived SYSCLK/register-derived TIM2 clock). This uses the observed APB/TIMPRE path. Report the difference from nominal PWM in Hz, percent and ppm alongside measurement uncertainty. Retain mean, sample standard deviation, minimum, maximum and range. Calculations from the current DSO-TC3 photographs remain exploratory and do not establish HSI error.

Append actual readings to [the measurement CSV](results/external-measurements.csv), with one profile, PWM mode and acquisition setup per analysis. Use --observation to select an individual photo. The tool rejects averaging different acquisition settings. Empty measured-frequency fields represent pending measurements.

```powershell
python experiments/000_bringup/scripts/external_measurement.py --reports experiments/000_bringup/results/clock-216-fixed/reports.json --measurements experiments/000_bringup/results/external-measurements.csv --observation A --instrument FNIRSI-DSO-TC3 --output experiments/000_bringup/captures/external-216-fixed.json
```

Supply `--timebase-ppm` only with a documented bound for the actual instrument. This calculates a timebase contribution. Probe loading, display resolution, trigger and temperature contributions still need assessment. The tool reports calculations without an HSI accuracy pass threshold.

## Optional MCO2 and tinySA

PC9 AF0 is MCO2 on CN12-1, with GND at CN12-9. Enabling MCO selects SYSCLK/5 and very-high-speed output drive. Nominal output is 3.2 MHz or 43.2 MHz. DS11532 table 68 specifies 100 MHz at OSPEEDR=11, VDD at least 2.7 V and 30 pF load. The 43.2 MHz option fits those conditions only when the actual loading meets them. GPIO speed, load capacitance, probe bandwidth and board stubs affect the observed waveform. [I/O AC characteristics](https://www.st.com/resource/en/datasheet/stm32f769ni.pdf#page=161). Reserve PC9 from SDMMC and keep its load light.

The exact tinySA model and RF accessories' specifications are pending. Its official comparison table gives different input limits for different models. A connection plan therefore remains BLOCKED until the model, port, attenuator power/bandwidth and DC-block specifications are known. [tinySA model comparison](https://www.tinysa.org/wiki/pmwiki.php?n=TinySA4.Comparison).

Use a high-input-impedance RF buffer rated for 3.3 V logic, feeding a 50 Ω source, then a rated DC block, the fixed 30 dB attenuator and the appropriate tinySA input. Confirm the buffer output power against every component's rating and the analyzer limit before connecting. A 30 dB pad still presents about 50 Ω at its input. GPIO directly driving that load would demand approximately 66 mA while high. The DC block removes DC downstream and retains the AC loading path.

For a properly terminated 3.3 Vpp square wave, the AC total power would be about +17.4 dBm into 50 Ω and the fundamental about +16.4 dBm. These are idealized bounds for sizing an interface, and assume a buffer able to drive the load. After 30 dB attenuation the corresponding fundamental is about −13.6 dBm. At 43.2 MHz use a buffer with adequate bandwidth, short connections and controlled impedance. Identify the fundamental and its harmonics with a narrow frequency span. Physical MCO and RF measurements await operator participation.
