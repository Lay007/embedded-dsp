# Experiment 002 results

[Русский](README_RU.md) · [Procedure and acceptance](../README.md)

The corrected ADC/DMA/FIR pipeline passed a 600.298-second host-timed normal run with 457,543 complete blocks and no recorded loss or error. The subsequent overload control detected four overwritten blocks and resumed processing. Host ownership tests passed with ASan/UBSan, including 100,000 event interleavings; six Python analyzer/replay tests passed.

| Evidence | Status |
| --- | --- |
| Ownership model / accounting | HOST PASS |
| Independent snapshot validator / negative controls | HOST PASS |
| Target firmware / linker placement | BUILD + Flash verification PASS |
| Live ADC/DMA smoke run | TARGET PASS, 10.757 host seconds |
| At least ten-minute normal stream | TARGET PASS, 600.298 host seconds |
| Deliberate foreground overload and recovery | TARGET PASS in smoke and stability runs |
| External analog input / ADC calibration / cache coherency | NOT TESTED |

[Raw ownership-test result](host/ownership.txt). The smoke run processed 8,292 complete blocks without loss. Its overload phase recorded four overwritten blocks, four skipped sequence numbers, one deferred stale block and one filter reset; processing resumed with no deadline miss. [Raw verified smoke](smoke-verified/uart.ndjson), [summary](smoke-verified/summary.json), [manifest](smoke-verified/manifest.json), [programming verification](smoke-verified/programmer.txt).

## Stability and overload measurements

NUCLEO-F767ZI MB1137, silicon Rev Z; PCB revision unknown. Nominal 216 MHz, ARM GNU 15.3.1, CMSIS-DSP v1.16.2, FPU on, I/D caches off, SysTick and telemetry interrupts on. The same verified ELF was used for smoke and stability; no reflash occurred between those runs. ADC1 sampled internal VREFINT, not an external waveform.

| Observation | Normal phase | Overload phase |
| --- | ---: | ---: |
| MCU elapsed time | 610.058 s | 10.001 s |
| Produced complete blocks | 457,543 | 7,500 |
| Processed complete blocks | 457,543 | 7,496 |
| Overwritten blocks / skipped sequence numbers | 0 / 0 | 4 / 4 |
| Deferred stale blocks / FIR resets | 0 / 0 | 1 / 1 |
| ADC, DMA, IRQ, copy, numeric, telemetry errors / deadline misses | 0 / 0 | 0 / 0 |
| Independently checked 64-output snapshots | 123 | 3 |
| Largest snapshot absolute error | 9.44e-8 | 7.92e-8 |

The normal phase covered at least 600.298 host monotonic seconds before the host sent the stop command; the MCU clock separately measured 610.058 seconds. This satisfies both duration requirements without claiming calibrated sample or CPU frequency. Normal processing covered 29,282,752 samples in complete blocks. Intentional stop left six samples in an incomplete tail, excluded from block accounting; the overload phase left ten.

Normal processing took 20,135 / 20,246.27 / 21,277 cycles (minimum / mean / maximum), including copy, conversion, FIR and finite checks. The largest observed ISR-to-completion interval was 66,537 cycles. At nominal 216 MHz these maxima correspond to 98.50 µs of processing and 308.04 µs of service time, below the nominal 1333.33 µs block period. During overload, the largest accepted service interval was 232,647 cycles (1077.07 µs). These are finite observed maxima, not WCET bounds or total CPU utilization; idle polling is active.

[Raw stability UART](stability/uart.ndjson), [host duration marks](stability/capture.json), [full counters and timing summary](stability/summary.json), [source/build/capture manifest](stability/manifest.json). The captured firmware sources correspond to commit `fd1d31c`; manifests retain exact source/fixture/executable hashes and compiled flags. Numerical comparisons cover the exported snapshots; every processed output was checked for finiteness on the MCU.

The DMA sample address reported by the MCU was `0x200233A0`, aligned to 32 bytes in SRAM1; the guarded DMA section occupies 320 bytes at `0x20023380`. ELF `size` reported text/data/bss of 11,436/8/15,004 bytes, including the test harness and memory reservations. Stack high-water was not measured. Local tests and documentation checks passed; the GitHub workflow has not been run remotely.

After the session, acquisition stopped and the MCU remained at nominal 216 MHz waiting for another UART `R`. External analog input, calibrated ADC amplitude/rate, cache coherency and audio output remain NOT TESTED.

## Failures retained and corrected

The [first attempt](smoke/uart.ndjson) failed: software DMA disable produced a TC event that was incorrectly treated as a completed half, and one post-stall block finished after its deadline. [Initial-build manifest](smoke/manifest.json). The [stop-only correction](stop-check/uart.ndjson) eliminated the order error but still failed the overload deadline, isolating the two problems. Its stop diagnostics measured flags `0` before disable and `0x20` afterwards with a nonzero remaining NDTR. [Intermediate manifest and source-patch checksum](stop-check/manifest.json), [patch from the base commit](stop-check/change-from-base.patch).

The fix drains real events before disabling the stream, discards the TC caused by abort, and admits a ready block only with at least 64,000 cycles left for processing. A deferred block remains visible to overwrite/gap accounting. Acceptance still requires zero normal losses/errors and a service interval below 288,000 cycles; numerical tolerances and raw failed observations were not changed. [DMA-disable behavior in AN4031](https://www.st.com/resource/en/application_note/an4031-stm32-spi-protocol.pdf#page=31).
