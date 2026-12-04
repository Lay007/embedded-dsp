# Experiment 002: ADC/DMA streaming FIR

[Русский](README_RU.md) · [Results](results/README.md)

Verify continuous acquisition, DMA buffer ownership, FIR processing and loss detection on NUCLEO-F767ZI. This first version samples internal VREFINT, so no external signal wiring or modules are required. It exercises the real ADC/DMA path with a largely DC input; external-input spectral measurements remain separate work.

```mermaid
flowchart LR
    T["TIM2: nominal 48 kHz"] --> A["ADC1 IN17: internal VREFINT"]
    A --> D["DMA2 Stream0: SRAM1, 2 x 64"]
    D --> C["Validated copy to CPU buffer"]
    C --> F["CMSIS FIR: 31 taps, float32"]
    F --> S["Counters, timing, sampled outputs"]
```

## Fixed configuration and acceptance

| Parameter | Contract |
| --- | --- |
| CPU / buses | Nominal 216 MHz; APB1 54 MHz, TIM2 108 MHz, APB2 108 MHz |
| Trigger | TIM2 update TRGO, PSC=0, ARR=2249; ADC EXTSEL=11, rising edge |
| ADC | ADC1_IN17 VREFINT, 12-bit; PCLK2/4=27 MHz; 480 sampling cycles |
| DMA | DMA2 Stream0/channel 0, halfword, circular 128 samples, HT/TC interrupts |
| Memory / caches | Explicit 32-byte-aligned buffer in SRAM1; I/D caches off |
| FIR | Experiment 001's frozen 31 coefficients, continuous float32 state, B=64 |
| Conversion | `float32(raw_code * float32(1/4095))`; output is dimensionless |
| Block period | Nominal 1.333333 ms / 288,000 core cycles |
| Normal run | At least 600 host monotonic seconds and 600,000 MCU milliseconds; zero loss/error/deadline counters |
| Overload control | One 1,080,000-cycle foreground stall with interrupts enabled; at least two overwritten blocks and a matching sequence gap; filter history reset and processing resumes |
| Numerical snapshots | First block, then roughly every five MCU seconds, and after a gap; all 64 outputs compared with an independent binary64 convolution using 30 preceding ADC codes |
| Tolerance | `abs(actual-reference) <= 2e-6 + 2e-5*abs(reference)`; finite outputs checked on every processed block |

Sampling uses about 17.78 µs of acquisition time at nominal ADCCLK. A two-millisecond startup wait is used after enabling the internal source/ADC. This is a transport/processing test, not VREFINT voltage calibration or an independent verification of 48 kHz.

## Ownership and failure policy

The completed half is available only until DMA starts writing it again. The ISR invalidates the half being reused and counts unread overwritten blocks. Main briefly masks interrupts, checks NDTR and pending flags, copies the inactive half to private RAM, then checks NDTR/flags again before claiming it. Masking CPU interrupts does not stop DMA. FIR runs on the private copy with interrupts enabled.

Block sequences expose skipped input. A gap resets FIR history and exports a numerical snapshot, instead of treating discontinuous samples as a continuous stream. Counters obey `produced = claimed + overwritten + ready_count` and `claimed = processed + inflight`. At a drained phase end, `produced = processed + overwritten` and the detected gap count must equal overwritten blocks. Counters cover complete 64-sample blocks; an incomplete tail of up to 63 samples at intentional stop is excluded.

ADC overrun, DMA errors, out-of-order/coalesced HT/TC flags, excessively delayed IRQs, rejected copies and damaged guards fail the run. ADC/DMA errors stop triggers and remain latched. No automatic recovery turns that run into PASS. The overload control delays foreground work only; IRQs remain enabled, so loss counters can be tested without intentionally losing DMA interrupt events.

UART uses a nonblocking transmit ring and TXE interrupts, below DMA IRQ priority. Formatting, output export and wire transmission are outside the processing interval. A dropped telemetry packet fails validation. DWT records exact min/max/sum/count for copy, conversion, FIR and finite checks, and the largest observed time from DMA ISR timestamp to processing completion. It does not measure a hard WCET or full acquisition latency; no percentile distribution is claimed.

## Build and host tests

Use Python 3.12+, GCC/CMake on Linux or WSL for host tests. From the repository root:

```bash
python3 -m unittest discover -s experiments/002_adc_dma/scripts -v
cmake -S experiments/002_adc_dma -B experiments/002_adc_dma/build/host
cmake --build experiments/002_adc_dma/build/host
experiments/002_adc_dma/build/host/exp002_adc_dma
```

The C test runs with ASan/UBSan and covers normal ownership, overwrite detection, in-flight processing, invalid ordering, NDTR boundaries and 100,000 deterministic event interleavings. Python checks configuration, independently recomputed numerical snapshots, accounting, telemetry gaps and negative controls. Synthetic test data is not target evidence.

Target build in PowerShell, with the same pinned dependencies as [Experiment 000](../000_bringup/README.md):

```powershell
$bundles = "$env:LOCALAPPDATA/stm32cube/bundles"
$env:Path = "$bundles/gnu-tools-for-stm32/15.3.1+st.1/bin;$bundles/ninja/1.13.2+st.1/bin;$env:Path"
cmake -S experiments/002_adc_dma -B experiments/002_adc_dma/build/target -G Ninja -DEXP002_TARGET=ON
cmake --build experiments/002_adc_dma/build/target
arm-none-eabi-size experiments/002_adc_dma/build/target/exp002_adc_dma.elf
```

For offline sources, use the three `FETCHCONTENT_SOURCE_DIR_*` settings in the bring-up guide. The experiment reuses its startup, clock/UART setup and DWT access unchanged. The dedicated [linker script](memory.ld) places RAM in SRAM1 and asserts DMA section bounds. Check `.dma_buffers` and the actual address reported by the firmware, rather than relying on a C variable's name.

## Hardware procedure

Obtain approval before replacing target Flash. Use Under Reset / hardware reset / 950 kHz. Keep external modules disconnected. No ADC GPIO, PWM output or MCO is configured. Connect only ST-LINK USB; DSO-TC3 and tinySA are not used.

After flashing and verification, the firmware waits for UART `R`. The capture tool sends it, collects the normal phase, then sends `F` only after both host and MCU duration requirements are met. The firmware drains acquisition, runs a ten-second overload phase with one nominal five-millisecond stall, then stops acquisition and reports completion. Another `R` starts a fresh session. Core clock remains 216 MHz after completion.

```powershell
python -m pip install -r experiments/002_adc_dma/requirements.txt
python experiments/002_adc_dma/scripts/analyze_stream.py --port COMx --normal-seconds 10 --smoke --output experiments/002_adc_dma/captures/smoke --elf experiments/002_adc_dma/build/target/exp002_adc_dma.elf
python experiments/002_adc_dma/scripts/analyze_stream.py --port COMx --output experiments/002_adc_dma/captures/stability --elf experiments/002_adc_dma/build/target/exp002_adc_dma.elf
python experiments/002_adc_dma/scripts/analyze_stream.py --input experiments/002_adc_dma/captures/stability --output experiments/002_adc_dma/captures/replay --elf experiments/002_adc_dma/build/target/exp002_adc_dma.elf
python tools/check_docs.py
```

Use the actual VCP port. Short runs require `--smoke` and remain labelled SMOKE, even if their counters pass. The full run takes at least ten minutes plus the overload phase. Preserve failed/partial captures. The output directory retains raw JSON lines, host monotonic duration marks, summary, actual compiled-source flags and source/fixture/executable hashes. Do not publish ST-LINK serial numbers or private Flash backups.

For missing UART, close other port users and verify that Experiment 002 is loaded. For a failed ownership or IRQ check, retain evidence before changing code; never loosen acceptance counters to hide lost input. External signal connections, cache coherency, ADC amplitude accuracy, spectral response and an audio output device are not tested here.

## Primary hardware sources

- [RM0410](https://www.st.com/resource/en/reference_manual/rm0410-stm32f76xxx-and-stm32f77xxx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf): memory architecture, DMA2 mapping table 28, ADC1_IN17, trigger table 98, DMA/OVR handling. F767 DMA can access DTCM through the CPU's AHBS port; SRAM1 is an explicit experiment choice, not a claim that F767 DTCM is inaccessible.
- [DS11532](https://www.st.com/resource/en/datasheet/stm32f769ni.pdf#page=170): VREFINT sampling/startup characteristics. The internal source is used without claiming a calibrated voltage.
- [Experiment 001](../001_fir/README.md): pinned CMSIS-DSP v1.16.2, coefficient provenance and float32 numerical contract.
