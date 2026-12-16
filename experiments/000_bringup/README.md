# Experiment 000 · NUCLEO-F767ZI bring-up

[Русский](README_RU.md) · [Observed results](results/README.md) · [Clock validation and probing](clock-validation.md)

Establish SWD access, a reproducible firmware build, a GPIO and UART heartbeat, two clock profiles and a validated cycle-counting path. The CMSIS-DSP smoke test checks one float32 and one Q15 dot product.

## Hardware and software

Use the ST-LINK USB connector CN1 on the MB1137 board and a data-capable cable. Leave external modules disconnected for this experiment. On the standard routing, LD1 is on PB0 and USART3 uses PD8 TX and PD9 RX with alternate function 7. Check solder bridges SB120/SB119 for LD1 and SB5/SB6 for the ST-LINK VCP on the physical board. UART uses 115200 baud, 8 data bits, no parity, one stop bit and no flow control. Record the PCB revision from its marking.

The firmware stays in [exp000_bringup](exp000_bringup/CMakeLists.txt). The STM32CubeIDE for VS Code project started from the Empty template. The startup assembly, linker script and Cube bundle pins remain with the project. The first configure fetches three archives by commit and verifies SHA-256 before extraction. It uses CMSIS-Core from CMSIS_5 release 5.9.0, STM32F7 device v1.2.10 and CMSIS-DSP v1.16.2. The build uses the STM32 device headers, system initialization and two DSP source files. Generated sources retain their original notices.

## Build

In VS Code, open `experiments/000_bringup/exp000_bringup` as a folder with STM32CubeIDE for VS Code enabled. Install the versions listed in Bundles Manager and use the CMake Tools Debug configure and build presets for the default 16 MHz build. For 216 MHz, choose Debug-216. The ELF is in `build/<preset>/exp000_bringup.elf`.

From the repository root on Windows, put the installed GNU Tools and Ninja bundle executables on the current PowerShell session's PATH. These commands keep both ELF files available.

```powershell
$bundles = "$env:LOCALAPPDATA/stm32cube/bundles"
$env:Path = "$bundles/gnu-tools-for-stm32/15.3.1+st.1/bin;$bundles/ninja/1.13.2+st.1/bin;$env:Path"
Set-Location experiments/000_bringup/exp000_bringup
cmake --preset Debug -B build/bringup-16
cmake --build build/bringup-16
cmake --preset Debug-216 -B build/bringup-216
cmake --build build/bringup-216
arm-none-eabi-size build/bringup-16/exp000_bringup.elf build/bringup-216/exp000_bringup.elf
arm-none-eabi-objdump -h build/bringup-216/exp000_bringup.elf
```


On Ubuntu 24.04, use the distribution packages. The same procedure runs in the cross-build workflow.

```bash
sudo apt-get install --no-install-recommends git cmake ninja-build gcc-arm-none-eabi libnewlib-arm-none-eabi
cd experiments/000_bringup/exp000_bringup
cmake --preset Debug -B build/bringup-16
cmake --build build/bringup-16
cmake --preset Debug-216 -B build/bringup-216
cmake --build build/bringup-216
```


The linker script gives code and the vector table 2 MiB of Flash starting at `0x08000000`. Its RAM region starts at `0x20000000` and covers 512 KiB, including DTCM and SRAM. The experiment uses this layout for CPU access. Check the specific bus and memory bank before adding DMA. Firmware uses Thumb, Cortex-M7, FPv5-D16 and the hard float ABI.

## SWD, programming and GDB

Check SWD before writing. If Flash already holds firmware, obtain approval to overwrite it and save an image outside the repository. For the 2 MiB device, CubeProgrammer reads the full Flash image with `-u 0x08000000 0x200000 <backup.bin>`. Run the commands below from the firmware directory. They use Under Reset with hardware reset at 950 kHz. Select the `build/bringup-216` ELF when testing that profile.

```powershell
$programmer = Get-ChildItem "$env:LOCALAPPDATA/stm32cube/bundles/programmer" -Filter STM32_Programmer_CLI.exe -Recurse |
    Select-Object -First 1 -ExpandProperty FullName
& $programmer -c port=SWD mode=UR reset=HWrst freq=950 -r32 0xE000ED00 4
& $programmer -c port=SWD mode=UR reset=HWrst freq=950 -w build/bringup-16/exp000_bringup.elf -v -rst
```


Start the GDB server using the CubeProgrammer location from the preceding example.

```powershell
$server = Get-ChildItem "$env:LOCALAPPDATA/stm32cube/bundles/stlink-gdbserver" -Filter ST-LINK_gdbserver.exe -Recurse |
    Select-Object -First 1 -ExpandProperty FullName
& $server -d -p 61234 -cp (Split-Path -Parent $programmer)
```

From a second PowerShell terminal in the firmware directory, open the matching debug ELF.

```powershell
$gdb = Get-ChildItem "$env:LOCALAPPDATA/stm32cube/bundles/gnu-gdb-for-stm32" -Filter arm-none-eabi-gdb.exe -Recurse |
    Select-Object -First 1 -ExpandProperty FullName
& $gdb build/bringup-16/exp000_bringup.elf
```

Run these commands in GDB.

```text
target remote localhost:61234
hbreak main
continue
```


Resume execution before capturing UART. On a HardFault, halt in GDB and inspect `p/x hardfault` for the stack pointer, EXC_RETURN and fault registers. MMFAR and BFAR are meaningful when the respective validity bits in CFSR are set.

## UART capture and validation

From the repository root, install pyserial, list ports, and capture the selected profile. Use `--port COMx` or `--port /dev/ttyACMx` when automatic selection is ambiguous. Set `--clock 216` and use distinct output files for the second profile.

```powershell
python -m pip install -r experiments/000_bringup/requirements.txt
python -m unittest discover -s experiments/000_bringup/scripts -v
python experiments/000_bringup/scripts/uart.py list
New-Item -ItemType Directory -Force experiments/000_bringup/captures
python experiments/000_bringup/scripts/uart.py capture --clock 16 --samples 10 `
    --log experiments/000_bringup/captures/16mhz.log `
    --json experiments/000_bringup/captures/16mhz.json `
    --csv experiments/000_bringup/captures/16mhz.csv
python experiments/000_bringup/scripts/uart.py check --clock 16 experiments/000_bringup/captures/16mhz.log
```


A complete report has DIAG, DSP, seven TIMING rows, CLOCK_CHECK and BOOT_OK. DIAG includes CPUID, device ID, revision, Flash size, clock configuration, FPU, cache state and DWT state. `reset_flags` is the raw reset-source bit mask from RCC_CSR before the firmware clears the flags. BOOT_OK reports the configured HCLK and the SysTick heartbeat timestamp.

## Experiment 003 host checks

Run from the repository root after changing the loopback parser or supplementary scope tooling. These checks do not access or program the board. Optional figures require `experiments/003_dac_adc/requirements-plots.txt`; live capture requires its `requirements.txt`. See the [supplementary guide](../003_dac_adc/scope_study.md) for acquisition commands.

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

For the independent offline audit use a separate Python 3.12 environment matching CI. Python 3.13 with NumPy 2.5.3 was also tested. The build above does not program Flash.

```powershell
python -m pip install numpy==1.26.4
python experiments/003_dac_adc/scripts/audit_scope.py
```

## Expected clock configuration

| Profile | SYSCLK/HCLK | PCLK1 | PCLK2 | Flash wait states |
| --- | ---: | ---: | ---: | ---: |
| HSI | 16 MHz | 16 MHz | 16 MHz | 0 |
| HSI + PLL | 216 MHz | 54 MHz | 108 MHz | 7 |

The 216 MHz profile uses HSI with PLLM=16, PLLN=432, PLLP=2, PLLQ=9, voltage scale 1 and OverDrive. Seven Flash wait states apply at 2.7–3.6 V. Check target supply voltage before running this profile. The reported frequencies are derived from registers and the nominal HSI frequency.

## Timing and DSP checks

DWT CYCCNT is enabled and checked for forward progress. Unsigned subtraction handles rollover for intervals shorter than one 32-bit counter period, about 268.4 s at 16 MHz or 19.9 s at 216 MHz. Cycle conversions use configured core frequency.

Each workload runs 32 times with SysTick interrupts enabled and cache state recorded. The empty bracket measures the read and call overhead, which remains in the reported counts. The firmware retains all 32 samples and reports minimum, lower median, nearest-rank p95 and p99, and maximum. The NOP, integer, float32 and float64 workloads each use 64 iterations. UART output runs after sampling. Protocol 2 repeats the workload measurements for each heartbeat. Earlier unversioned captures retain startup samples. The 32 ms SysTick check allows a 2% window around the expected cycles. Both counters share the core clock, so this validates their relationship. Use MCO or GPIO and an independent instrument to measure oscillator frequency.

The dot products use four samples with exactly representable float32 values and signed Q15 integers. The expected float32 result is 13, printed as 104 after scaling by 8. The Q15 result is a raw 64-bit accumulator in 34.30 format with expected value 33554432. Both are compared with scalar references on the MCU.

## Troubleshooting

CI's Ubuntu 24.04 Newlib package can omit `PRId64` despite including `<inttypes.h>`. Q63 telemetry uses standard `%lld` with matching `long long` arguments. This build-portability workaround retains recorded hardware evidence unchanged. See [CI coverage and reproduction](../../docs/ci.md).

- HotPlug fails during device identification. Use Under Reset with hardware reset at 950 kHz. [SWD observations](results/README.md).
- Missing SWD target. Check target voltage, CN1 cable and the ST-LINK-to-target jumpers. Close other debug sessions.
- Missing UART. Confirm the port belongs to ST-LINK, close other serial monitors, check the PD8/PD9 routing and resume or reset the MCU after debugging.
- Wrong clock reported. Verify the exact ELF you programmed. Reproduce at 16 MHz and check the supply, OverDrive and Flash latency before retrying 216 MHz.
- Build cannot find GCC or Ninja. Check the bundle versions and PATH in the shell that runs CMake. Use a new binary directory when switching toolchains.
- Dependency download stalls. Use the archive URLs and SHA-256 values from [dependencies.cmake](exp000_bringup/cmake/dependencies.cmake). After verifying and extracting the archives, point CMake to them with `FETCHCONTENT_SOURCE_DIR_CMSIS_CORE`, `FETCHCONTENT_SOURCE_DIR_CMSIS_DSP` and `FETCHCONTENT_SOURCE_DIR_STM32F7_DEVICE`.

## References

- [UM1974, Nucleo-144 MB1137 hardware and solder bridges](https://www.st.com/resource/en/user_manual/dm00244518-stm32-nucleo-144-boards-mb1137-stmicroelectronics.pdf#page=27)
- [RM0410, STM32F76xxx/STM32F77xx registers and clock setup](https://www.st.com/resource/en/reference_manual/rm0410-stm32f76xxx-and-stm32f77xxx-advanced-armbased-32bit-mcus.pdf)
- [UM1905, ST clock setup example with OverDrive and seven Flash wait states](https://www.st.com/resource/en/user_manual/um1905-description-of-stm32f7-hal-and-lowlayer-drivers-stmicroelectronics.pdf#page=30)

## Startup observer host checks

The separate [Startup Transient study](../004_dac_adc_startup/README.md) uses the running Experiment 003 firmware. These tests simulate host events without a board. Live registration requires the existing pyserial dependency.

```powershell
python -m unittest discover -s experiments/004_dac_adc_startup -v
python -m ruff check experiments/004_dac_adc_startup
python tools/check_docs.py
```
