# Experiment 005: bit-exact FIR from C++ to Cortex-M7 and FPGA

[Русский](README_RU.md) · [Plan](plan.md) · [Numeric contract](numeric_contract.md) · [Report](report.md) · [Status](status.md)

One Q1.15 FIR definition is checked in portable C, C++, CMSIS-DSP, Cortex-M7 DSP instructions and SystemVerilog. Every output is compared as an integer. Implementations with a different rounding contract are compared with their own reference.

**Status.** Host, RTL simulation, emulated Cortex-M7 and out-of-context routing are complete. No Experiment 005 firmware has run on a board, so this experiment has no cycle counts yet.

## Layout

| Path | Content |
| --- | --- |
| [numeric_contract.md](numeric_contract.md) | Equation, rounding profiles, accumulator width, error terms |
| [vectors](../../tests/vectors/005_bit_exact_fir/README.md) | Snapshot of 40 cases from cpp-dsp-showcase, locked by SHA-256 |
| `src/` | Test suite shared by PC and board, benchmark firmware |
| `scripts/vectors.py` | Lock check and independent integer recomputation |
| `scripts/analyze.py` | Rechecks NDJSON evidence on the PC |
| `scripts/emulate_m7.py` | Runs the ARM image in Unicorn |
| `scripts/numeric_study.py` | Rounding bias, spectra and Experiment 003 replay |
| `results/` | Machine-readable summaries |
| [fir_q15_dual.c](../../algorithms/fir/fir_q15_dual.c) | Contract-compliant kernel with two MACs per instruction |

The RTL and its testbench are in zynq-sdr-course: `blocks/block_05_fpga_hdl_flow/rtl/fir_q15_stream.sv`.

## Verification method

1. The generator in cpp-dsp-showcase computes exact accumulators and rounds them as fractions. Its seven legacy cases must reproduce the existing CSV files.
2. `vectors.py` recomputes everything with a transposed FIR and shift-only rounding.
3. The C suite runs five kernels on 40 cases and 11 block sizes, twice each. Before every run the state holds nonzero data that initialization must clear.
4. `analyze.py` computes the expected output hash itself. A faulty comparison on the device therefore cannot report success. Float outputs are transferred in full for one block size and checked against the error bound; the other sizes must have the same hash.
5. A negative control uses the wrong rounding rule and must fail in exactly the predicted number of outputs.

The first mismatch of a run is printed with sample index, input window, taps, accumulator, expected and actual values and the error in LSB.

## Test scenarios

`manifest.json` records purpose, seed, sizes, tie count and checksum for each case.

| Requirement | Cases |
| --- | --- |
| Impulse, step, positive and negative DC | `impulse`, `step`, `dc_positive`, `dc_negative` |
| One and two tones | `tone`, `two_tone` |
| Seeded random signal and taps | `random_1` … `random_127`, `random_lowpass` |
| Alternating full scale | `alternating`, `alternating_rails` |
| Positive and negative saturation | `saturate_positive`, `saturate_negative`, `rail_ties` |
| Half-LSB boundaries | `half_lsb`, `half_lsb_near`, `rail_ties`, `ties_dense`, `legacy_ties` |
| Accumulator stress and cancellation | `accumulator_max_*`, `accumulator_min_127`, `cancellation`, `legacy_wide_sum` |
| Block transitions | `block_boundary`, and all cases at all block sizes |
| Reset and initial state | second pass of every case |
| Asymmetric taps, 31 taps | `impulse`, `legacy_stream`; `random_31` and the low-pass cases |
| Zero input, zero taps, -32768 | `zero_input`, `zero_taps`, `endpoint` |
| Input shorter than the filter | `short_input` |

## Host reproduction

Python 3.12+, CMake 3.20+ and GCC, Clang or MSVC are required. The first configuration downloads the pinned CMSIS-DSP archive. Run from the repository root:

```sh
cmake -S experiments/005_bit_exact_fir -B experiments/005_bit_exact_fir/build/host -DEXP005_SANITIZE=ON
cmake --build experiments/005_bit_exact_fir/build/host --config Release
ctest --test-dir experiments/005_bit_exact_fir/build/host -C Release --output-on-failure
```

Omit `-DEXP005_SANITIZE=ON` with MSVC. `-DEXP005_CMSIS_HOST_UNROLL=ON` reproduces the CMSIS-DSP 1.16.2 fallback defect described in the report. Its `kernels` test is expected to fail.

Rounding study and cross-repository check:

```sh
python -m pip install -r experiments/005_bit_exact_fir/requirements.txt
python experiments/005_bit_exact_fir/scripts/numeric_study.py experiments/005_bit_exact_fir/results/numeric_study.json --check
python experiments/005_bit_exact_fir/scripts/vectors.py --source ../cpp-dsp-showcase
```

To adopt a new vector set, commit it in cpp-dsp-showcase and run the last command with `--sync`. Repeat with `--directory` for the zynq-sdr-course snapshot.

## Firmware and emulation

Use the ARM toolchain setup from [Experiment 001](../001_fir/README.md#target-build).

```sh
cmake -S experiments/005_bit_exact_fir -B experiments/005_bit_exact_fir/build/target-216 -G Ninja -DEXP005_TARGET=ON
cmake --build experiments/005_bit_exact_fir/build/target-216
cmake -S experiments/005_bit_exact_fir -B experiments/005_bit_exact_fir/build/emulation -G Ninja -DEXP005_TARGET=ON -DEXP005_EMULATION=ON
cmake --build experiments/005_bit_exact_fir/build/emulation
python experiments/005_bit_exact_fir/scripts/emulate_m7.py experiments/005_bit_exact_fir/build/emulation/exp005_fir.elf raw.ndjson
python experiments/005_bit_exact_fir/scripts/analyze.py --input raw.ndjson --output experiments/005_bit_exact_fir/build/emulation/checks
```

Unicorn's Cortex-M7 has no double-precision FPU. The emulation image therefore uses software `double`, which only the checking code needs. The disassembly of all five kernel objects is identical in both images.

## Board run (not performed)

Obtain approval before changing Flash. The board currently belongs to Experiment 004; its firmware must be restorable. Program and verify `build/target-216/exp005_fir.elf` with the Under Reset procedure from [Experiment 000](../000_bringup/README.md), then run:

```sh
python experiments/005_bit_exact_fir/scripts/analyze.py --port COMx --output experiments/005_bit_exact_fir/captures/target-216
```

The firmware repeats a complete frame: numeric checks, then 1000 timed calls after eight warm-up calls for an empty call and five kernels at blocks 16, 32, 64, 128 and 256. Harness, compiler flags, clock and caches match Experiment 001. The taps are the Experiment 001 low-pass filter quantized to Q1.15, also for float32. `-DEXP005_CACHES=ON` builds a separate variant with both caches enabled; do not compare it with Experiment 001. Repeat the 16, 64 and 128-sample float results first. If they disagree with Experiment 001, resolve that before using the Q15 timings.
