# Experiment 001 results

[Русский](README_RU.md) · [Reproduction and contract](../README.md)

The host and both MCU clock profiles passed all 70 combinations of implementation, signal and block schedule per run. Maximum absolute error against the binary64 oracle was approximately `1.45e-7` in each run. Both implementations preserved bitwise output identity across block partitions. At 216 MHz and B=64, CMSIS took about 5.60 times fewer median cycles than the portable baseline in this run.

| Check | Result |
| --- | --- |
| Portable C and CMSIS-DSP numerical comparison | HOST + TARGET PASS, 70 checks per run |
| Coefficient order, history, partial blocks, complete tail | HOST + TARGET PASS |
| API validation and reset; state-buffer guards | HOST + TARGET PASS |
| AddressSanitizer / UndefinedBehaviorSanitizer | HOST PASS, no diagnostics in this run |
| Independent analyzer, clock-register and frozen-vector tests | PASS, 6 tests |
| 216 MHz firmware | BUILD + Flash verification + TARGET PASS |
| 16 MHz firmware | BUILD + Flash verification + TARGET PASS |
| DWT kernel performance | TARGET, 9 timing sets per profile |
| ADC/DMA, real-time streaming, audio modules | NOT TESTED, outside this experiment |

The host used WSL Ubuntu, GCC 13.3.0, `-O2`, sanitizers, no fast-math/FMA contraction/LTO and CMSIS-DSP v1.16.2 with loop unrolling. [Raw host output](host/uart.ndjson), [independently computed errors](host/summary.json) and [source/executable manifest](host/manifest.json).

## Measured kernel cycles

NUCLEO-F767ZI, silicon Rev Z; PCB revision unknown. ARM GNU 15.3.1, CMSIS-DSP v1.16.2, `-O2`, FPU on, I/D caches off, SysTick interrupts on. Each value is the median of 101 calls after eight warm-up calls. State updates and measurement overhead are included; empty-call overhead is not subtracted.

| Nominal core clock | Block | C cycles/block | CMSIS cycles/block | C / CMSIS |
| --- | ---: | ---: | ---: | ---: |
| 16 MHz | 16 | 9,225 | 2,056 | 4.49 |
| 16 MHz | 64 | 35,597 | 7,085 | 5.02 |
| 16 MHz | 128 | 70,770 | 13,841 | 5.11 |
| 216 MHz | 16 | 18,205 | 3,559 | 5.12 |
| 216 MHz | 64 | 70,739 | 12,641 | 5.60 |
| 216 MHz | 128 | 140,840 | 24,745 | 5.69 |

For B=64 at 216 MHz: 1105.30 cycles/sample for C and 197.52 for CMSIS. Nominal block-time estimates are 327.50 µs and 58.52 µs, against a model deadline of 1333.33 µs at 48 kHz. At 16 MHz the C baseline's median exceeds this model deadline at every tested block size; CMSIS is below it. These kernel-only observations establish neither streaming operation nor a worst-case execution bound.

The empty-call median was 70 cycles at 16 MHz and 116 at 216 MHz. More cycles per call at 216 MHz do not contradict shorter estimated execution time. Flash wait states differ (0 versus 7), with caches disabled in both profiles. This experiment does not isolate which memory/pipeline effects account for the cycle increase. Absolute clock accuracy was not measured.

## Evidence and resources

- [16 MHz raw UART](target-16/uart.ndjson), [min/median/p95/p99/max](target-16/summary.json), [manifest](target-16/manifest.json), [sanitized programming log](target-16/programmer.txt).
- [216 MHz raw UART](target-216/uart.ndjson), [min/median/p95/p99/max](target-216/summary.json), [manifest](target-216/manifest.json), [sanitized programming log](target-216/programmer.txt).

The selected 16 MHz frame had sequence 0; the 216 MHz frame had sequence 1. Capture at 216 MHz joined the first frame after its beginning: that leading partial frame is retained in the raw log, and the analyzer selected the next complete frame. Every sample in the selected frames was independently checked on the host. Manifests record the base commit, dirty-tree state, source/fixture/executable hashes and actual compiled-source flags without absolute machine paths. Local checks passed; the new GitHub Actions workflow has not been run remotely.

| Build | text | data | bss |
| --- | ---: | ---: | ---: |
| 16 MHz | 117,132 B | 2,180 B | 7,164 B |
| 216 MHz | 117,356 B | 2,180 B | 7,164 B |

These `size` totals include fixtures, the binary64 oracle, UART and test harness, not just the FIR kernel. One target backend context is 792 bytes; benchmark input/output buffers total 1024 bytes. Stack high-water is not measured.

The board was left running Experiment 001 at nominal 216 MHz. PA0 PWM and MCO are not enabled. ADC/DMA ownership, cache coherency and streaming overruns remain future work.
