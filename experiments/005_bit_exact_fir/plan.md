# Experiment 005 plan: bit-exact FIR from C++ to Cortex-M7 and FPGA

[Русский](plan_RU.md) · [Guide](README.md) · [Numeric contract](numeric_contract.md)

This plan was written before the Experiment 005 kernels, firmware and RTL. The four-rule audit of the existing 117 outputs preceded it and is listed as prior evidence.

## Question

Can one Q1.15 FIR definition produce identical integers in portable C, C++, Cortex-M7 code and SystemVerilog? Where implementations differ, which clause of their numeric contracts accounts for every differing sample?

## Prior evidence

The committed `fir_q15` vectors have 117 outputs and five exact ties, all in the `ties` case. Recomputing them from the exact accumulator gives:

| Rule | User | Differences from the CSV |
| --- | --- | ---: |
| ties away from zero | `fir_q15.c`, `fixed_fir.hpp`, CSV generator | 0 |
| ties to even | SDR course `practice/fir-q15/reference.py` | 2 (`ties` 0 and 1) |
| ties toward +∞ | SDR course RTL, `(sum + 16384) >>> 15` | 2 (`ties` 1 and 3) |
| floor | CMSIS-DSP `arm_fir_q15`, documented truncation | 43 |

Each implementation follows its own documentation. These are different contracts, not defects.

## Hypotheses and how they can fail

1. The difference between two correct implementations is fully explained by the rounding rule. *Refuted by* any mismatch that remains after selecting the matching profile column.
2. Random full-scale tests are enough to detect a wrong nearest rule. *Refuted by* zero differences between nearest rules in the random cases.
3. An accumulator of `32 + floor(log2 M)` signed bits is sufficient and necessary for arbitrary Q1.15 taps. *Refuted by* a wrong result at that width, or by correct results on the stress case with one bit less.
4. Results do not depend on block size, input gaps or output stalls. *Refuted by* any difference between partitions or handshake patterns.
5. A contract-compliant dual-MAC kernel costs little more than CMSIS-DSP Q15 on Cortex-M7. This needs target timing and stays open without a board run.

## Fixed configuration

- Vectors: 40 cases from cpp-dsp-showcase, locked by SHA-256 and source commit.
- Blocks: 1, 2, 3, 5, 7, 16, 31, 32, 64, 128 and 256; two passes per stream, with nonzero history before reinitialization.
- Kernels: C float32, CMSIS float32, C Q15, CMSIS Q15 and dual-MAC Q15.
- Target timing: STM32F767ZI, nominal 216 MHz, 31 taps, blocks 16 to 256, `-O2`, caches off and loop unrolling on, as in Experiment 001.
- RTL: parallel, folded and pipelined schedules, all four rounding rules, parameterized accumulator width, ready/valid on both sides.
- FPGA part for synthesis: `xc7z020clg400-2`, 10 ns clock, as in the SDR course.

## Procedure and acceptance

| Phase | Acceptance |
| --- | --- |
| 1. Contract | Rules, widths and output length are defined before implementation |
| 2. Vectors | Generator `--check` passes; snapshots match the lock |
| 3. C and C++ | Q15 differs in 0 samples; float32 is inside the forward error bound; ASan and UBSan are clean |
| 4. RTL | Real simulation compares every output; stalls, gaps and reset cause no loss, duplicate or reorder |
| 5. STM32 | Firmware builds; target execution is separate and needs Flash approval |
| 6. CI | Each repository passes alone; the cross-repository check uses a fixed commit |
| 7. Report | Every number links to a file or command |

A negative control is required: a deliberately different rounding rule must produce exactly the number of mismatches listed in the manifest.

## Connections and evidence limits

No board, jumper or instrument is needed for the host, RTL or synthesis stages. The Experiment 004 firmware remains untouched. Emulated Cortex-M7 instructions test functional results but provide no cycle counts. Out-of-context routing is not a board measurement. Experiment 003 recordings are replayed only as realistic ADC input, separately from the arithmetic verdict.
