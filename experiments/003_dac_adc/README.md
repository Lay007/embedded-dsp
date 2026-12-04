# Experiment 003: dynamic DAC/ADC loopback

[Русский](README_RU.md) · [Engineering plan](plan.md) · [Results](results/README.md)

Acquire a contiguous dynamic input/output record for the existing 31-tap FIR using the MCU DAC and an external jumper. The [plan](plan.md) and [contract](contract.json) define the hypotheses, stimuli, sequence, acceptance criteria and limits before implementation.

The operator confirmed PA4/CN11-32 and PA0/CN11-28 are free and approved this pin choice. Keep the jumper disconnected during preparation. Physical connection and Flash replacement have not yet been performed for this experiment.

## Build and host verification

The implementation reuses the pinned startup/clock/DWT support from Experiment 000 and the unchanged ownership, UART transmitter and SRAM1 linker from Experiment 002. New code owns the DAC, external ADC trigger and full-record capture. Seven Python tests cover the independent oracle, phase-delay gate, disconnected input, allowed source lag, frozen data hashes and corrupted protocol/output records.

From the repository root:

```powershell
python experiments/003_dac_adc/scripts/generate_stimuli.py --verify
python -m unittest discover -s experiments/003_dac_adc/scripts -v
python experiments/003_dac_adc/scripts/analyze_loopback.py --model --output experiments/003_dac_adc/captures/model
$bundles = "$env:LOCALAPPDATA/stm32cube/bundles"
$env:Path = "$bundles/gnu-tools-for-stm32/15.3.1+st.1/bin;$bundles/ninja/1.13.2+st.1/bin;$env:Path"
cmake -S experiments/003_dac_adc -B experiments/003_dac_adc/build/target -G Ninja
cmake --build experiments/003_dac_adc/build/target
arm-none-eabi-size experiments/003_dac_adc/build/target/exp003_dac_adc.elf
python tools/check_docs.py
```

Python tests/model use only the standard library; Linux/WSL Python 3.12+ is also supported. Use the three `FETCHCONTENT_SOURCE_DIR_*` source directories from [Experiment 000](../000_bringup/README.md) for offline CMake builds. Frozen [stimuli and provenance](../../tests/vectors/003_dac_adc/README.md) must not be regenerated to hide an implementation failure. MODEL records are explicitly labelled and cannot substitute for hardware evidence.

## Wiring and target capture

The source pins are approved, but Flash permission and physical readiness are separate pending steps. Once the concrete build is approved, disconnect USB power and connect **CN11-32 (PA4, DAC_OUT1) to CN11-28 (PA0, ADC1_IN0)**. Both are even pins of CN11; identify pin 1 from the board marking/manual before counting. Do not use a supply contact. Remove modules and scope probes from these pins for the first capture, then restore ST-LINK CN1 USB power and confirm readiness. The board shares ground internally; no second jumper is required. [UM1974 table 21](https://www.st.com/resource/en/user_manual/dm00244518-stm32-nucleo-144-boards-mb1137-stmicroelectronics.pdf#page=70).

Use the verified Under Reset / hardware reset / 950 kHz path to program and verify `build/target/exp003_dac_adc.elf`. The firmware waits for UART `R`; DAC output is disabled while idle. After `R`, each case captures 4096 pairs into RAM, stops the timer/DMA and exports 64 sequential chunks. ADC acquisition stops at the 64th real block boundary. A one-second acquisition timeout and error counters reject incomplete captures. Source/ADC DMA errors and DAC underrun remain visible; stop-induced TC is not treated as acquired data.

```powershell
python -m pip install -r experiments/003_dac_adc/requirements.txt
python experiments/003_dac_adc/scripts/analyze_loopback.py --port COMx --output experiments/003_dac_adc/captures/hardware --elf experiments/003_dac_adc/build/target/exp003_dac_adc.elf
python experiments/003_dac_adc/scripts/analyze_loopback.py --input experiments/003_dac_adc/captures/hardware/uart.ndjson --output experiments/003_dac_adc/captures/replay --elf experiments/003_dac_adc/build/target/exp003_dac_adc.elf
```

Replace COMx with the actual VCP port. Raw serial captures survive failed validation. Each accepted directory contains the full raw input/output record, numerical/response/timing summary and source/build hashes. The MCU's transport `pass` flag is insufficient: the host separately checks physical signal structure and the complete numerical record. No target result is currently claimed.

Optional plotting after an accepted physical run:

```powershell
python -m pip install -r experiments/003_dac_adc/requirements-plots.txt
python experiments/003_dac_adc/scripts/plot_loopback.py --input experiments/003_dac_adc/captures/hardware/uart.ndjson --output experiments/003_dac_adc/captures/figures
```

The script rejects MODEL evidence and records raw/plot hashes and plotting versions. The figure compares acquired input with MCU output; its axes use normalized codes and nominal frequency, not calibrated volts/hertz. See the [plan](plan.md) for acceptance and limitations.
