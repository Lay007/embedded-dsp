# NUCLEO-F767ZI

[Русский](README_RU.md)

Initial target platform. Experiment 000 contains diagnostic firmware, build instructions and observed results.

Start with [Experiment 000: board bring-up](bringup.md).

Bring-up must establish the exact board revision, clock configuration, toolchain versions, debug connection, UART settings, memory map and supported DMA paths. Follow the board user manual and datasheet before connecting external modules.

## State of the lab board

Updated 2026-12-23 after the [Experiment 005 session](../../experiments/005_bit_exact_fir/board_results.md). Before it, two equal reads of the Flash held the Experiment 003 image. Afterwards the complete Flash was restored with the same hash, and `ready` arrived after RESET. Jumper and oscilloscope were confirmed by the operator, not measured. **Confirm this state before relying on it and update it after every session.**

| Item | State | Source |
| --- | --- | --- |
| Flash | Experiment 003 image, also used by Experiment 004; ELF SHA-256 `d849b656f3a887c4e16657be21e973b83c9126e7674a15e6af63c4a8f3a7fda8` | [manifest](../../experiments/003_dac_adc/results/hardware/manifest.json) |
| Behavior after a start | Sends `ready` once and waits for `R`; one frame of three signals per `R`; DAC off while waiting | [Experiment 003](../../experiments/003_dac_adc/README.md) |
| Jumper | Installed: D24, CN7-17 (PA4, DAC) to D32, CN10-29 (PA0, ADC1_IN0) | [scope study](../../experiments/003_dac_adc/results/scope-study/final_report.md) |
| Oscilloscope | Tip and ground disconnected | [Experiment 004 pilots](../../experiments/004_dac_adc_startup/pilot_results.md) |
| Supply and UART | USB at CN1; USART3 on PD8 and PD9 through the ST-LINK virtual COM port, 115200 8N1 | [Experiment 000](../../experiments/000_bringup/README.md) |
| Programming | SWD, Under Reset with hardware reset, 950 kHz. HotPlug does not work on this setup | [Experiment 000](../../experiments/000_bringup/results/README.md) |

What follows from this for other images:

- The Experiment 001 and 005 images configure only PB0, PD8 and PD9. PA0 and PA4 stay in their reset state, so the jumper can remain installed. Disconnect the supply before moving it.
- The Experiment 001 and 005 images repeat their frames. A capture started after a power cycle therefore still receives a complete one.
- The Experiment 003 image sends `ready` only once, and the virtual COM port appears seconds after the power returns. Check a restored image with **RESET**, not with a power cycle. A missing `ready` after a power cycle is no evidence of a bad restore.
- On the Experiment 001 and 005 images the first frame after any start has the number 0. A RESET is proven only if the next capture receives frame 0 again, so it has to start within about 3 s after the button.
- Whoever writes another image restores the Experiment 003 image, or records here what the Flash holds. Experiment 004 depends on it.

Reference resources: [ST NUCLEO-F767ZI](https://www.st.com/en/evaluation-tools/nucleo-f767zi.html), [CMSIS-DSP](https://github.com/ARM-software/CMSIS-DSP).

See the [roadmap](../../docs/roadmap.md).
