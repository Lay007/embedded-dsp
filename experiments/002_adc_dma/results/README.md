# Experiment 002 results

[Русский](README_RU.md) · [Procedure and acceptance](../README.md)

The corrected firmware passed the short live ADC/DMA/FIR test and deliberate overload control. The at-least-ten-minute stability run is in progress; its result is still pending. Host ownership tests passed with ASan/UBSan, including 100,000 event interleavings; six Python analyzer/replay tests passed.

| Evidence | Status |
| --- | --- |
| Ownership model / accounting | HOST PASS |
| Independent snapshot validator / negative controls | HOST PASS |
| Target firmware / linker placement | BUILD + Flash verification PASS |
| Live ADC/DMA smoke run | TARGET PASS, 10.757 host seconds |
| At least ten-minute normal stream | IN PROGRESS, result pending |
| Deliberate foreground overload and recovery | TARGET PASS in smoke run |
| External analog input / ADC calibration / cache coherency | NOT TESTED |

[Raw ownership-test result](host/ownership.txt). The smoke run processed 8,292 complete blocks without loss. Its overload phase recorded four overwritten blocks, four skipped sequence numbers, one deferred stale block and one filter reset; processing resumed with no deadline miss. [Raw verified smoke](smoke-verified/uart.ndjson), [summary](smoke-verified/summary.json), [manifest](smoke-verified/manifest.json), [programming verification](smoke-verified/programmer.txt).

## Failures retained and corrected

The [first attempt](smoke/uart.ndjson) failed: software DMA disable produced a TC event that was incorrectly treated as a completed half, and one post-stall block finished after its deadline. [Initial-build manifest](smoke/manifest.json). The [stop-only correction](stop-check/uart.ndjson) eliminated the order error but still failed the overload deadline, isolating the two problems. Its stop diagnostics measured flags `0` before disable and `0x20` afterwards with a nonzero remaining NDTR. [Intermediate manifest and source-patch checksum](stop-check/manifest.json), [patch from the base commit](stop-check/change-from-base.patch).

The fix drains real events before disabling the stream, discards the TC caused by abort, and admits a ready block only with at least 64,000 cycles left for processing. A deferred block remains visible to overwrite/gap accounting. Acceptance still requires zero normal losses/errors and a service interval below 288,000 cycles; numerical tolerances and raw failed observations were not changed. [DMA-disable behavior in AN4031](https://www.st.com/resource/en/application_note/an4031-stm32-spi-protocol.pdf#page=31).
