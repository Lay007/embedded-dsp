# Experiment 003 results

[Русский](README_RU.md) · [Plan and acceptance](../plan.md)

Status: ready for the first physical run. Pin availability is confirmed by the operator; wiring and Flash approval are pending. No Experiment 003 firmware has been written to the target.

| Evidence | Status |
| --- | --- |
| Plan and frozen acceptance contract | Documented |
| Frozen stimuli / analyzer | HOST PASS: checksums, Ruff and seven Python tests |
| Synthetic complete-record protocol | [MODEL PASS](model/summary.json): three cases, 12,288 pairs |
| Target firmware | BUILD PASS: GNU Arm 15.3.1, SRAM1 placement inspected |
| Dynamic physical loopback | NOT TESTED |
| FIR response and delay on recorded ADC input | NOT TESTED |

The model's largest absolute FIR residual is 2.86e-8. Its input is synthetic, its output is a rounded reference convolution and its timing fields are placeholders. This tests analysis and protocol handling; it does not execute CMSIS-DSP or measure a board. [Raw MODEL record](model/uart.ndjson) and [source manifest](model/manifest.json) retain this distinction.

The built ELF contains 20,304 bytes of text, 8 bytes of initialized data and 47,856 bytes of BSS, including DMA storage and the linker heap/stack reservation. The `.dma_buffers` section starts at `0x20029380` with 32-byte alignment. These are build observations, not runtime results. Reproduction commands are in the [experiment entry](../README.md).

The first physical run will assess source structure, complete-record FIR agreement, response, delay and error counters against the unchanged [contract](../contract.json). Absolute frequency/amplitude calibration and enabled-cache operation remain outside acceptance.
