# Earlier Experiment 000 records

Retained records before the external oscilloscope photographs were added. [Current report](README.md).

[Русский](history_RU.md) · [Reproduction guide](../README.md)

## Initial audit

The repository already had a platform guide, foundation documents and a documentation CI workflow. The STM32CubeIDE project was an untracked Empty template within the experiment directory. Its cached configuration used STM32Cube bundles, and its application entered an empty loop. A clean build of the original project with GCC 15.3.1, system CMake 4.4.4 and Ninja 1.13.2 linked an ELF with 1,064 B of Flash and 1,976 B of RAM per the linker. The vector table started at `0x08000000`.

## SWD observations

On 2026-12-02, STM32CubeProgrammer 2.24.0 connected in normal SWD mode at 4 MHz through ST-LINK firmware V2J49M36. It reported 3.21 V, device ID 0x451, Rev Z and 2 MiB of Flash. A read of CPUID returned 0x411FC270. Windows identified COM7 as the ST-LINK virtual COM port. The previous image had populated vectors. A full 2,097,152-byte copy was read to private local storage before programming.

### Earlier recovery attempts

After the 16 MHz GDB session, CubeProgrammer reported `Unable to get core ID`. Reconnection, Hot Plug and Under Reset attempts returned the same error. Windows still enumerated the ST-LINK VCP, and the 16 MHz image still returned UART reports. The cause of the SWD failure is open.

On 2026-12-02, after restarting VS Code, CubeProgrammer still reported `Unable to get core ID`. OpenOCD read SWD DPIDR `0x5BA02477` but failed to examine the Cortex-M7 in both direct and HLA modes. Direct SWD also failed under hardware reset at two adapter speeds and in five attempts timed to the start of a UART report. The 16 MHz firmware continued to return valid UART reports. [OpenOCD build used for the check](https://github.com/xpack-dev-tools/openocd-xpack/releases/tag/v0.12.0-7).

### After updating ST-LINK to V2J49M36

The operator reported the following results at 950 kHz. Target voltage was 3.21–3.22 V. CubeProgrammer identified device `0x451`, Rev Z, with 2 MiB of Flash.

| Connection mode | Result |
| --- | --- |
| Normal | PASS |
| Under Reset | PASS |
| HotPlug | FAIL on two attempts |

The HotPlug errors were `Unable to read device id from ROM table.` and `Cannot identify the device.` On the subsequent CLI check, Normal with software reset returned `Unable to read device id from ROM table` and `DEV_TARGET_RESET_ERR`. Under Reset with hardware reset read CPUID `0x411FC270` and provided a working path to program and verify the 216 MHz image.

The firmware executes `__WFI()` between UART reports and wakes on SysTick. The application and the linked `SystemInit` leave `SCB->SCR.SLEEPDEEP` at its reset value, so this path enters ordinary Sleep. The source has no `WFE`, Stop entry or `DBGMCU_CR` configuration. It reads `DBGMCU->IDCODE` for the report. GPIO initialization configures PB0 and PD8/PD9 and preserves the reset functions of PA13 (SWDIO) and PA14 (SWCLK). [Idle loop](../exp000_bringup/Src/main.c#L73-L76) · [GPIO initialization](../exp000_bringup/Src/board.c#L70-L84) · [STM32F767 pinout](https://www.st.com/resource/en/datasheet/stm32f767ig.pdf#page=79).

The running program can plausibly affect HotPlug. HotPlug attaches without reset, and the STM32F7 Sleep debug clock depends on `DBGMCU_CR.DBG_SLEEP`. The debugger's setting and the core's exact state during the failed attempts were unobserved, so the link to Sleep remains a hypothesis. HotPlug is a known limitation of this experiment. Under Reset is the verified programming path. [RM0410, debug in low-power modes](https://www.st.com/resource/en/reference_manual/rm0410-stm32f76xxx-and-stm32f77xxx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=1912) · [CubeProgrammer connection modes](https://dev.st.com/stm32cube-docs/prog/2.24.0/en/docs/markup/CubeProg_Command_Lines.html).

## Verified builds

| Windows Debug build | Flash, bytes | RAM, bytes |
| --- | ---: | ---: |
| Original Empty template | 1,064 | 1,976 |
| 16 MHz diagnostic | 37,920 | 5,560 |
| 216 MHz diagnostic | 38,288 | 5,560 |

The diagnostic sizes are from the GNU linker. Both images are little-endian ARM ELF32 with an EABI hard-float tag. The vector table remains at `0x08000000`. The `.data` load address is in Flash and its run address is `0x20000000`. The RAM figure includes the linker reservation for heap and stack.

Windows used GCC and G++ 15.3.1, binutils 2.45.1.20260126, CMake 4.4.4 and Ninja 1.13.2. The STM32CubeIDE 3.12.0 extension wrapper also built the 16 MHz ELF with its bundled CMake 4.4.3. Direct CMake downloads stalled on this host, so the clean configure runs reused downloaded archives verified against the pinned SHA-256 values. The tool bundles were found under the local STM32Cube bundle directory. ST-LINK GDB Server was 7.14.0 and `arm-none-eabi-gdb` reported 16.3.90.20250906-git.

Both profiles also linked in Ubuntu 24.04 under WSL with GCC 13.2.1, CMake 3.28.3 and Ninja 1.11.1. This check reused the local CMSIS source trees and used an extracted Ubuntu toolchain. The Ubuntu linker reported 32,248 B of Flash at 16 MHz, 32,616 B at 216 MHz and 5,096 B of RAM in both builds.

## 16 MHz target run

CubeProgrammer wrote and verified the 37,920-byte ELF and reset the MCU. GDB reached a hardware breakpoint in `main()`. With PB0 configured for output, reads of GPIOB_ODR before three successive calls to `board_toggle_led()` returned bit 0 values of 0, 1 and 0. The PCB marking and the LED's optical output were outside this observation.

At 115200 8N1 the UART tool validated ten consecutive reports, from 1,045 through 10,045 SysTick ticks. SYSCLK, HCLK, PCLK1 and PCLK2 were reported as 16 MHz. FPU access was enabled, both caches were disabled and DWT CYCCNT was running. Both CMSIS-DSP results matched their scalar references. DWT counted 511,967 cycles over the 32 ms SysTick interval (nominal 512,000), equivalent to 31,997 µs at the configured clock. External clock accuracy remains unmeasured. [Raw UART capture](uart-16mhz.txt).

## 216 MHz target run

On 2026-12-02, CubeProgrammer 2.24.0 wrote and verified the 38,288-byte Debug ELF via Under Reset with hardware reset at 950 kHz, then reset the MCU. The UART tool validated ten consecutive reports at 115200 8N1, from 1,034 through 10,034 SysTick ticks. The firmware reported 216 MHz for SYSCLK and HCLK, 54 MHz for PCLK1 and 108 MHz for PCLK2. FPU access and DWT CYCCNT were enabled. Both caches were disabled.

DWT counted 6,911,919 cycles over the 32 ms SysTick interval, against a nominal 6,912,000 cycles. Both CMSIS-DSP dot products matched their scalar references (float32: 13, raw Q15 accumulator: 33,554,432). The SysTick comparison validates timing against the configured clock. Absolute frequency was outside the scope of this run. [Raw UART capture](uart-216mhz.txt).

## Reproduction checks

Use [the experiment guide](../README.md) for tool discovery, CMake, Flash, GDB and UART commands. The following commands replay both verified captures and run the host checks from the repository root.

```powershell
python experiments/000_bringup/scripts/uart.py check --clock 16 experiments/000_bringup/results/uart-16mhz.txt
python experiments/000_bringup/scripts/uart.py check --clock 216 experiments/000_bringup/results/uart-216mhz.txt
python -m unittest discover -s experiments/000_bringup/scripts -v
python -m ruff check experiments/000_bringup/scripts tools/check_docs.py
python tools/check_docs.py
```

Seven parser tests, Ruff and the documentation checker passed locally. The GitHub workflow defines host checks and a two-profile cross-build. Hardware validation uses the attached board and the UART tool.

## Clock validation, protocol 2

All four variants were programmed and verified using Under Reset with hardware reset at 950 kHz. GDB reached main() for both clock profiles. GPIOB_ODR alternated 0/1/0 and TIM2_CNT changed between stops. Timer registers confirmed PSC, ARR and CCR1. Optical LED observation and the waveform at the pin have status NOT TESTED. GDB emitted a CP1252 encoding warning while breakpoints and memory reads succeeded.

| Parameter | 16 MHz | 216 MHz |
| --- | --- | --- |
| Configured SYSCLK | 16 MHz | 216 MHz |
| Register-derived SYSCLK | 16000000 Hz | 216000000 Hz |
| Externally estimated SYSCLK | NOT TESTED | NOT TESTED |
| TIM2 clock | 16000000 Hz | 108000000 Hz |
| PWM expected, constant / fixed | 1000 / 1000 Hz | 1000 / 6750 Hz |
| PWM measured | NOT TESTED | NOT TESTED |
| MCO2 optional nominal / actual configuration | 3.2 MHz / OFF | 43.2 MHz / OFF |
| MCO measured | NOT TESTED | NOT TESTED |
| DWT expected, 32 ms | 512000 | 6912000 |
| DWT mean, fixed PWM build | 511985 | 6911911 |
| CMSIS-DSP float32 / Q15 | PASS / PASS | PASS / PASS |
| FPU access | PASS, enabled | PASS, enabled |
| I-Cache / D-Cache state | PASS, disabled / disabled | PASS, disabled / disabled |
| Stability, fixed PWM build | PASS, short capture | PASS, 612.055 s host, 622 reports |
| Physical PWM / optical LED | NOT TESTED / NOT TESTED | NOT TESTED / NOT TESTED |

### DWT

| Build | n | Mean | Sample std. dev. | Min | Max | Absolute error | Signed error, % | Overhead min/max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 16-constant | 13 | 511968 | 0.0 | 511968 | 511968 | 32 | -0.006250000 | 63/102 |
| 16-fixed | 13 | 511985 | 0.0 | 511985 | 511985 | 15 | -0.002929688 | 63/102 |
| 216-constant | 14 | 6911984 | 0.0 | 6911984 | 6911984 | 16 | -0.000231481 | 111/149 |
| 216-fixed | 622 | 6911911 | 0.0 | 6911911 | 6911911 | 89 | -0.001287616 | 111/149 |

Measurements were rerun for every report. Zero sample standard deviation reflects identical counts in this run. The long test's 622 reports span 621 SysTick seconds. No sequence gaps, parse errors, parameter changes or unexpected resets were detected. The HardFault handler would stop UART, and this transmission failure was unobserved. SysTick and DWT share a time source. A separate startup test forced a real DWT rollover and passed in both profiles.

Builds ran on Windows with GCC 15.3.1, CMake 4.4.4 and Ninja 1.13.2 and on Ubuntu 24.04 WSL with GCC 13.2.1, CMake 3.28.3 and Ninja 1.11.1. WSL covered both PWM modes and the 216 MHz MCO option. Windows also built the 16 MHz MCO option. Physical MCO output has status NOT TESTED. Builds reused the pinned dependency source trees locally. The Flash image used in the long run matched the final 216-fixed build by SHA-256.

### Evidence

- 16-constant. [UART](clock-16-constant/uart.txt), [decoded reports](clock-16-constant/reports.json), [summary](clock-16-constant/summary.json), [DWT CSV](clock-16-constant/dwt.csv), [build identity](clock-16-constant/build.json).
- 16-fixed. [UART](clock-16-fixed/uart.txt), [decoded reports](clock-16-fixed/reports.json), [summary](clock-16-fixed/summary.json), [DWT CSV](clock-16-fixed/dwt.csv), [build identity](clock-16-fixed/build.json).
- 216-constant. [UART](clock-216-constant/uart.txt), [decoded reports](clock-216-constant/reports.json), [summary](clock-216-constant/summary.json), [DWT CSV](clock-216-constant/dwt.csv), [build identity](clock-216-constant/build.json).
- 216-fixed. [UART](clock-216-fixed/uart.txt), [decoded reports](clock-216-fixed/reports.json), [summary](clock-216-fixed/summary.json), [DWT CSV](clock-216-fixed/dwt.csv), [build identity](clock-216-fixed/build.json).
- GDB. [16 MHz](clock-16-fixed/gdb.txt), [216 MHz](clock-216-fixed/gdb.txt).

build.json records the base Git HEAD, dirty working tree, source hashes and Flash SHA-256. The tested source changes are uncommitted. Build, capture and external measurement commands are in the [procedure](../clock-validation.md). The target is left at 216 MHz with fixed PWM, nominally 6.75 kHz on PA0. MCO is disabled.

### Commands

```text
cmake --preset <Debug or Debug-216> -B build/clock-<MHz>-<mode> -DEXP000_PWM_MODE=<constant or fixed>
cmake --build build/clock-<MHz>-<mode>
STM32_Programmer_CLI -c port=SWD mode=UR reset=HWrst freq=950 -w <matching.elf> -v -rst
ST-LINK_gdbserver -d -k --halt --frequency 950 -p 61235 -cp <CubeProgrammer bin>
GDB: target remote localhost:61235, hbreak main, continue, hbreak board_toggle_led, continue, memory reads, detach
python scripts/monitor.py --clock 216 --duration 612 --minimum-span 600 --output captures/stability-216-fixed
python scripts/monitor.py --clock <MHz> --duration 14 --minimum-span 10 --output results/clock-<variant>
```

This stage changed CMakeLists.txt, main.c and smoke.c and added clock_validation.h/.c, clock_reports.py, monitor.py, external_measurement.py, save_evidence.py, report-v2.schema.json and test_clock_reports.py. test_uart.py gained a regression test for a truncated final capture line. It also updated uart.py, the PWM CI matrix, guides and both reports. Result artifacts are linked above. External measurements, PCB revision and direct schematic inspection remain open. HotPlug remains a nonblocking limitation.

Documentation checks, Ruff and all 13 Python tests passed locally. The CI matrix now covers both PWM modes. GitHub Actions execution for these changes awaits publication.

All 662 complete protocol 2 records were replayed with the final parser and validated against report-v2.schema.json using jsonschema 4.25.1. Timed captures retain any partial final UART line in the raw file. File validation processes newline-terminated records, matching live serial capture.
