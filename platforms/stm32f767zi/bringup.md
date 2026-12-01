# Experiment 000: board bring-up

Status: PLANNED. The steps and firmware snippet below have not yet been tested on the project board.

## Objective

Establish SWD connectivity, a reproducible build, a UART heartbeat, and a known clock configuration before starting DSP benchmarks. Do not connect external modules yet.

## Host setup (Windows)

Install or locate [STM32CubeMX](https://www.st.com/en/development-tools/stm32cubemx.html), [STM32CubeCLT](https://www.st.com/en/development-tools/stm32cubeclt.html) and [STM32CubeProgrammer](https://www.st.com/en/development-tools/stm32cubeprog.html). Install the [ST-LINK driver](https://www.st.com/en/development-tools/stsw-link009.html) if Windows does not enumerate the interfaces. Record actual versions, including STM32CubeF7, GCC, CMake and Ninja; do not assume a version from a download page.

Connect the board using the ST-LINK USB connector (CN1 on the standard MB1137 board); use a data-capable cable. Leave the target USB OTG connector and external hardware disconnected. Check the board revision and jumpers against [UM1974](https://www.st.com/resource/en/user_manual/um1974-stm32-nucleo144-boards-mb1137-stmicroelectronics.pdf).

PowerShell:

```powershell
Get-PnpDevice -PresentOnly | Where-Object { $_.FriendlyName -match 'ST-LINK|STLink|STM32|Virtual COM' } | Format-Table Status,Class,FriendlyName -AutoSize
[System.IO.Ports.SerialPort]::GetPortNames()
Get-Command arm-none-eabi-gcc,cmake,ninja,STM32_Programmer_CLI -ErrorAction SilentlyContinue
```

Tools not in PATH may still be installed. In CubeProgrammer select ST-LINK/SWD and Connect. Record detected device and connection result. Do not change option bytes, protection settings or erase flash for the connectivity check.

## Generate the first firmware

Use CubeMX board selector NUCLEO-F767ZI; initialize board peripherals if prompted, then disable unrelated peripherals as needed. Verify:

- SYS debug: Serial Wire.
- USART3 asynchronous, PD8 TX / PD9 RX, 115200 baud, 8 data bits, no parity, one stop bit, no flow control. This is the standard ST-LINK virtual COM routing; confirm solder bridges for the actual board.
- First clock baseline: HSI 16 MHz directly as SYSCLK, AHB/APB prescalers 1, PLL off. Verify clock configuration in CubeMX. Do not start at 216 MHz: first separate connectivity from PLL/overdrive/flash-latency issues.
- No DMA, RTOS or cache changes needed for the first heartbeat. Record actual generated configuration.
- Project name: bringup; toolchain CMake/GCC if available in the installed CubeMX release. Save the .ioc and generated source in a dedicated project under platforms/stm32f767zi/bringup after inspecting files and licenses.

In the generated main.c, add the following in the corresponding USER CODE sections. Keep generated peripheral initialization and error handling intact.

USER CODE BEGIN Includes:

```c
#include <stdio.h>
#include <inttypes.h>
```

Inside the generated while (1) loop, in its USER CODE section:

```c
char msg[96];
int n = snprintf(msg, sizeof msg,
    "BOOT_OK,hclk_hz=%" PRIu32 ",tick_ms=%" PRIu32 "\r\n",
    HAL_RCC_GetHCLKFreq(), HAL_GetTick());
if (n > 0 && (size_t)n < sizeof msg) {
    if (HAL_UART_Transmit(&huart3, (uint8_t *)msg,
                          (uint16_t)n, 100) != HAL_OK) {
        Error_Handler();
    }
}
HAL_Delay(1000);
```

The snippet assumes CubeMX generated huart3 and MX_USART3_UART_Init(). It reports configured HCLK, not an independently measured clock. Tick values are sampled before transmission, so the interval includes UART and loop overhead.

Build using the generated CMake preset names (inspect with cmake --list-presets); for example, if the generator provides Debug:

```powershell
cmake --preset Debug
cmake --build --preset Debug
```

Locate the generated ELF. Flash with CubeProgrammer (ST-LINK/SWD, download and verify the ELF, then reset/run). Use a serial terminal at 115200 8N1 or the PowerShell capture below. Replace COMx with the detected port:

```powershell
$p = [System.IO.Ports.SerialPort]::new('COMx',115200,'None',8,'One')
$p.ReadTimeout = 3000
$p.Open()
try { 1..10 | ForEach-Object { $p.ReadLine().TrimEnd() } }
finally { $p.Close() }
```

Expected format (illustrative, not a measurement): BOOT_OK,hclk_hz=16000000,tick_ms=1234.

## Evidence and next steps

Record board revision, MCU ID (omit unique device serial in public logs), ST-LINK firmware, actual tool versions, .ioc, build command and log, flash/verify outcome, ten consecutive heartbeat lines, and clock configuration. Record any failures. If no serial output, check COM ownership, USART3 pin routing, baud, reset/run, and USB cable before changing clock settings.

Acceptance for this substep: SWD connects, the firmware builds and verifies, and the UART heartbeat appears after reset. Next: establish the 216 MHz configuration with the correct clock source, voltage scaling/overdrive, flash latency and bus prescalers; confirm independently with a timer or MCO and suitable instrument if claiming measured frequency. Then add DWT timing and ADC/DMA.

Related: [Issue #1](https://github.com/Lay007/embedded-dsp/issues/1), [Issue #2](https://github.com/Lay007/embedded-dsp/issues/2).
