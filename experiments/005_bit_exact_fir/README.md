# Experiment 005: bit-exact FIR from C++ to Cortex-M7 and FPGA

[Русский](README_RU.md) · [Plan](plan.md) · [Numeric contract](numeric_contract.md) · [Report](report.md) · [Status](status.md) · [Board plan](hardware_plan.md) · [Board results](board_results.md)

One Q1.15 FIR definition is checked in portable C, C++, CMSIS-DSP, Cortex-M7 DSP instructions and SystemVerilog. Every output is compared as an integer. Implementations with a different rounding contract are compared with their own reference.

**Status.** Host, RTL simulation, emulated Cortex-M7 and out-of-context routing are complete. The firmware ran on the board on 2026-12-23 at 216 MHz without caches: all Q15 outputs are bit-exact and the cycles are in the [board results](board_results.md). Caches and an FPGA board have not been measured.

## Layout

| Path | Content |
| --- | --- |
| [numeric_contract.md](numeric_contract.md) | Equation, rounding profiles, accumulator width, error terms |
| [vectors](../../tests/vectors/005_bit_exact_fir/README.md) | Snapshot of 40 cases from cpp-dsp-showcase, locked by SHA-256 |
| `src/` | Test suite shared by PC and board, benchmark firmware |
| `scripts/vectors.py` | Lock check and independent integer recomputation |
| `scripts/analyze.py` | Rechecks NDJSON evidence on the PC |
| `scripts/emulate_m7.py` | Runs the ARM image in Unicorn |
| `scripts/trace_m7.py` | Observes which kernel each timed interval really calls |
| `scripts/numeric_study.py` | Rounding bias, spectra and Experiment 003 replay |
| `scripts/rounding_study.py` | Parameter sweeps and counterexamples for the tie rules |
| `scripts/mutation_test.py` | Injects defects into temporary copies and names the tests that notice |
| `scripts/firmware_mutation.py` | Builds broken benchmark images and runs them in the emulator |
| `scripts/session.py` | Records a board capture and registers its origin |
| `scripts/baseline.py` | Judges stages A to E from the registered raw logs |
| `scripts/board_session.ps1` | Performs the board procedure step by step and stops at the first failure |
| `scripts/capture_on_event.py` | Starts a capture at the moment of a RESET or supply interruption |
| `scripts/board_evidence.py` | Checks the published board run and computes the tables again |
| `scripts/flash_lines.py` | Counts how often a kernel moves to another Flash line, in the emulator |
| `scripts/compare_images.py` | Compares the timed interval and the kernels of two images |
| [hardware_plan.md](hardware_plan.md) | Stages, comparability with Experiment 001 and board procedure |
| [board_results.md](board_results.md) | Measured cycles, comparison and analysis |
| [results/target-216](results/target-216/README.md) | Raw logs, manifest and comparison of the board run |
| `results/` | Machine-readable summaries |
| [fir_q15_dual.c](../../algorithms/fir/fir_q15_dual.c) | Contract-compliant kernel with two MACs per instruction |

The RTL and its testbench are in zynq-sdr-course: `blocks/block_05_fpga_hdl_flow/rtl/fir_q15_stream.sv`.

## Verification method

1. The generator in cpp-dsp-showcase computes exact accumulators and rounds them as fractions. Its seven legacy cases must reproduce the existing CSV files.
2. `vectors.py` recomputes everything with a transposed FIR and shift-only rounding.
3. The C suite runs five kernels on 40 cases and 11 block sizes, twice each. Before every run the state holds nonzero data that initialization must clear.
4. `analyze.py` computes the expected output hash itself. A faulty comparison on the device therefore cannot report success. Float outputs are transferred in full for one block size and checked against the error bound; the other sizes must have the same hash.
5. A negative control uses the wrong rounding rule and must fail in exactly the predicted number of outputs.

The analyzer accepts a record only if the program exited with 0, every record holds exactly the fields of the protocol, with their types and ranges, and both CMSIS probes required for that build are present. Only combinations that a program really has are accepted:

| Program | Mode | Source | Required in addition to the numeric checks |
| --- | --- | --- | --- |
| host | `checks` | `--run`, `--input` | odd-tap probe; SMLALD probe unless built with sanitizers; no timing |
| host | `negative_control`, only with `--negative-control` | `--run`, `--input` | mismatch records in the predicted number |
| emulated Cortex-M7 | `checks` | `--input` | both probes, 42 timed series, an execution trace of each |
| emulated Cortex-M7 | `benchmark`, only with `--benchmark-only` | `--input` | 42 timed series and traces; **no** numeric checks |
| NUCLEO-F767ZI | `checks` | `--port`, `--input` | both probes, 42 timed series, clock registers, [plausible durations](hardware_plan.md#plausibility-of-the-durations) |

The summary states separately what the record supports, because one kind of evidence does not imply another:

| `evidence` | PC | Emulator | Board |
| --- | --- | --- | --- |
| Numerical result | recomputed | recomputed | recomputed |
| Right output in memory after each timed call | no timed calls | hash | hash |
| Declared kernel executed | no timed calls | entry of every call; arithmetic of four calls in 1000 | not observed, only a lower limit of the duration |
| Call inside the timed interval | no timed calls | every call | not observed |
| Performance | no | no | measured |

A program prints exactly one frame. A board repeats its frame, and a capture may start or stop anywhere: the first line may be damaged and the last frame unfinished. Every complete frame must pass and continue the same run. A damaged line elsewhere, a record between frames, a repeated `begin` or `end`, a repeated field, a failed verdict or a mismatch in a partial frame reject the capture. Field order, spaces and CRLF have no influence. Without a complete frame the result is `INCOMPLETE`.

The output directory always describes the latest attempt: `raw.ndjson`, `stderr.txt` and `summary.json` with `PASS`, `FAIL` or `INCOMPLETE`, a reason and the SHA-256 of the raw record. Exit codes are 0, 1 and 3. `analyze.py --verify --output DIR` recomputes a stored PASS from its raw record.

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

Rounding studies, mutation test and cross-repository check:

```sh
python -m pip install -r experiments/005_bit_exact_fir/requirements.txt
python experiments/005_bit_exact_fir/scripts/numeric_study.py experiments/005_bit_exact_fir/results/numeric_study.json --check
python experiments/005_bit_exact_fir/scripts/rounding_study.py experiments/005_bit_exact_fir/results/rounding_study.json --check
python experiments/005_bit_exact_fir/scripts/mutation_test.py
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
python experiments/005_bit_exact_fir/scripts/analyze.py --input raw.ndjson --image experiments/005_bit_exact_fir/build/emulation/exp005_fir.elf --output experiments/005_bit_exact_fir/build/emulation/checks
python experiments/005_bit_exact_fir/scripts/emulate_m7.py experiments/005_bit_exact_fir/build/target-216/exp005_fir.elf trace.ndjson --benchmark-only
python experiments/005_bit_exact_fir/scripts/analyze.py --input trace.ndjson --image experiments/005_bit_exact_fir/build/target-216/exp005_fir.elf --benchmark-only --output experiments/005_bit_exact_fir/build/target-216/trace
python experiments/005_bit_exact_fir/scripts/firmware_mutation.py
```

The `--benchmark-only` commands trace the unmodified image that is programmed into the board. The last command builds 35 broken images in a temporary directory and takes about three minutes on 20 threads. Pass `--cmake-option=-DFETCHCONTENT_SOURCE_DIR_CMSIS_DSP=...` and the matching options for `CMSIS_CORE` and `STM32F7_DEVICE` to avoid downloading the dependencies for every image. `--only M1 M2` selects single mutants.

Unicorn's Cortex-M7 has no double-precision FPU. The emulation image therefore uses software `double`, which only the checking code needs. The emulator also runs the benchmark code. Its cycle counter returns synthetic numbers, so these records contain no timing. The disassembly of all five kernel objects is identical in both images.

**Execution trace.** `trace_m7.py` sets hooks on the six kernel entries and on reads of the cycle counter. The firmware is not changed. For each of the 42 series the trace must show 1008 intervals of the form *counter read, declared kernel, counter read*, the right buffers and length, a reported time equal to the interval it belongs to, and an output that was replaced completely. In four measured calls of each series every instruction is observed while the original run goes on: the products are counted, and the declared kernel itself must have stored all output bytes. The hash of the image and the number of the series select these calls. The analyzer computes the same list on its own and takes the hash from the ELF given with `--image`. A missing, duplicated, cloned or shared symbol ends the run as `INCOMPLETE`. A kernel inlined into its caller is refused, because its calls can no longer be identified. A read of a system register that the emulator does not model, other than the cycle counter, also ends the run as `INCOMPLETE`. The trace cannot exclude a defect inside the kernel in a call outside this sample.

## Board run (not performed)

Follow the [board plan](hardware_plan.md). It needs approval (see the [status](status.md#next-step)), a Flash backup and a repeated Experiment 001 measurement before any Q15 timing is used.

The firmware repeats a complete frame: numeric checks, then 1000 timed calls after eight warm-up calls in each series. The `q15_taps` series run an empty call and five kernels at blocks 16, 32, 64, 128 and 256 with the Experiment 001 low-pass filter quantized to Q1.15. The `exp001` series use the original float taps and noise at 16, 64 and 128 samples. Before every call the firmware complements the output buffer, and after it hashes the call number and all output bytes with FNV-1a. Both happen outside the timed interval. The PC recomputes the hash from the reference outputs. This shows that every call left the correct output, not that the processor executed particular instructions; see the [report](report.md#third-review). Records of protocol 2, which used a weaker checksum, are refused. `-DEXP005_CACHES=ON` builds a separate variant with both caches enabled; do not compare it with Experiment 001.
