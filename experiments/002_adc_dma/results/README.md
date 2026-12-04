# Experiment 002 results

[Русский](README_RU.md) · [Procedure and acceptance](../README.md)

Preparation complete: host ownership tests passed with ASan/UBSan, including 100,000 event interleavings; four Python analyzer tests passed. The target ELF builds at nominal 216 MHz. `.dma_buffers` occupies 320 bytes at `0x20023360` in SRAM1; the actual ADC sample address will be checked in UART.

| Evidence | Status |
| --- | --- |
| Ownership model / accounting | HOST PASS |
| Independent snapshot validator / negative controls | HOST PASS |
| Target firmware / linker placement | BUILD PASS |
| Live ADC/DMA smoke run | NOT TESTED |
| At least ten-minute normal stream | NOT TESTED |
| Deliberate foreground overload and recovery | NOT TESTED |
| External analog input / ADC calibration / cache coherency | NOT TESTED |

[Raw ownership-test result](host/ownership.txt). Programming and actual hardware results remain pending operator approval. No target throughput or timing claim follows from these host/build results.
