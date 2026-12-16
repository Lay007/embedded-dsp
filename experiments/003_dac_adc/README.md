# Experiment 003: dynamic DAC/ADC loopback

[Русский](README_RU.md) · [Engineering plan](plan.md) · [Results](results/README.md)

**Status. Baseline and supplementary DSO-TC3 cycle complete.** The baseline passed, an earlier separate probe repeat failed and all 20 subsequent A/B/C/A2 runs passed the original checks. The [independent audit](audit.md) confirms the calculations. The causes of the RMS change and first-sample excursion remain open.

The additional DSO-TC3 control study has a separate [pre-implementation plan](scope_plan.md), [capture/diagnostic guide](scope_study.md) and [evidence report](results/scope-study/README.md). The original contract and acceptance remain unchanged.

The complete A/B/C/A2 cycle and publication figures are in the [final report](results/scope-study/final_report.md). The [startup investigation proposal](startup_plan.md) is separate planned work.

Acquire a contiguous dynamic input/output record for the existing 31-tap FIR using the MCU DAC and an external jumper. The [plan](plan.md) and [contract](contract.json) define the hypotheses, stimuli, sequence, acceptance criteria and limits before implementation.

The first physical run passed all three cases at nominal 216 MHz. The operator installed the loopback through ST Zio: **CN7-17 / D24 (PA4) → CN10-29 / D32 (PA0)**. These are the same MCU signals as the originally proposed CN11-32 → CN11-28 connection. Flash programming and verification were separately approved and completed. See the [measured results and figure](results/README.md).

## Build and host verification

The implementation reuses the pinned startup/clock/DWT support from Experiment 000 and the unchanged ownership, UART transmitter and SRAM1 linker from Experiment 002. New code owns the DAC, external ADC trigger and full-record capture. Nine original Python tests cover the independent oracle, phase-delay gate, disconnected input, allowed source lag, frozen data hashes, corrupted protocol/output records and reset-triggered host capture.

See [Experiment 000](../000_bringup/README.md#experiment-003-host-checks) for build, parser test and NumPy audit commands.

Python tests/model use only the standard library; Linux/WSL Python 3.12+ is also supported. Use the three `FETCHCONTENT_SOURCE_DIR_*` source directories from [Experiment 000](../000_bringup/README.md) for offline CMake builds. Frozen [stimuli and provenance](../../tests/vectors/003_dac_adc/README.md) must not be regenerated to hide an implementation failure. MODEL records are explicitly labelled and cannot substitute for hardware evidence.

## Wiring and target capture

For reproduction, obtain permission for any new Flash change. Disconnect USB power before changing the jumper. Connect **CN7-17 / D24 (PA4, DAC_OUT1) to CN10-29 / D32 (PA0, ADC1_IN0)**, as used in the measured run. Identify pin 1 from the board marking/manual before counting; do not use a supply contact. Remove external modules and scope probes from these pins, then restore ST-LINK CN1 USB power. The board shares ground internally; no second jumper is required. [UM1974 table 19, pages 63–64](https://www.st.com/resource/en/user_manual/dm00244518-stm32-nucleo-144-boards-mb1137-stmicroelectronics.pdf#page=63). The original CN11-32 → CN11-28 route is an alternative access to PA4 → PA0, not an additional required jumper; see [table 21](https://www.st.com/resource/en/user_manual/dm00244518-stm32-nucleo-144-boards-mb1137-stmicroelectronics.pdf#page=70).

Use the verified Under Reset / hardware reset / 950 kHz path to program and verify `build/target/exp003_dac_adc.elf`. The firmware waits for UART `R`; DAC output is disabled while idle. After `R`, each case captures 4096 pairs into RAM, stops the timer/DMA and exports 64 sequential chunks. ADC acquisition stops at the 64th real block boundary. A one-second acquisition timeout and error counters reject incomplete captures. Source/ADC DMA errors and DAC underrun remain visible; stop-induced TC is not treated as acquired data.

```powershell
python -m pip install -r experiments/003_dac_adc/requirements.txt
python experiments/003_dac_adc/scripts/analyze_loopback.py --port COMx --output experiments/003_dac_adc/captures/hardware --elf experiments/003_dac_adc/build/target/exp003_dac_adc.elf
python experiments/003_dac_adc/scripts/analyze_loopback.py --input experiments/003_dac_adc/captures/hardware/uart.ndjson --output experiments/003_dac_adc/captures/replay --elf experiments/003_dac_adc/build/target/exp003_dac_adc.elf
```

Replace COMx with the actual VCP port. Raw serial captures survive failed validation. Each accepted directory contains the full raw input/output record, numerical/response/timing summary and source/build hashes. The MCU's transport `pass` flag is insufficient: the host separately checks physical signal structure and the complete numerical record. The committed [TARGET capture](results/hardware/uart.ndjson) can be replayed with `--input` using a fresh output directory. Its capture-time manifest is retained unchanged.

Optional plotting after an accepted physical run:

```powershell
python -m pip install -r experiments/003_dac_adc/requirements-plots.txt
python experiments/003_dac_adc/scripts/plot_loopback.py --input experiments/003_dac_adc/captures/hardware/uart.ndjson --output experiments/003_dac_adc/captures/figures
```

The script rejects MODEL evidence and records raw/plot hashes and plotting versions. The figure compares acquired input with MCU output; its axes use normalized codes and nominal frequency, not calibrated volts/hertz. See the [plan](plan.md) for acceptance and limitations.

## Scope capture using the RESET button

The existing target firmware does not acquire automatically on reset: it emits `ready` and waits for `R`. The host option below waits for a fresh Experiment 003 `ready` with `setup=true`, then sends exactly one `R`. This enables manual RESET to start a scope capture without changing Flash. It ignores an older session before fresh readiness and refuses to start after failed setup.

```powershell
python experiments/003_dac_adc/scripts/analyze_loopback.py --port COMx --after-reset --output experiments/003_dac_adc/captures/reset-01 --elf experiments/003_dac_adc/build/target/exp003_dac_adc.elf
```

Start the command and wait for its readiness-wait message. Arm DSO-TC3 Single with a rising edge, DC, ×1, 1 V/div and 200 µs/div, with the tip on D24 and ground on CN10-27. Then press **RESET** on the Nucleo once, not the user button. The host launches the three existing bursts and retains UART data; it does not change their 4096-sample length or fixed acceptance. A Single capture may catch DAC startup rather than the intended step edge; identify the event from the image before interpreting it. FIR output remains in RAM.

The tool allows 120 seconds to wait for reset and another 120 seconds after readiness for acquisition/export. It exits after one session. For another attempt, use a fresh output directory and rearm the tool and scope. Reset during an active capture can invalidate it. Raw UART data is retained even when validation fails; scope-connected residual failures remain failures. Host tests passed; a physical button-triggered capture is pending.
