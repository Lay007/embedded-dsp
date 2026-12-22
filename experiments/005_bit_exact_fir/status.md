# Experiment 005 status

[Русский](status_RU.md) · [Guide](README.md) · [Plan](plan.md) · [Report](report.md)

Updated 2026-12-22. The state is recorded here so that work can resume without other notes. PASS means executed with a passing result; NOT RUN means prepared but not executed.

## Phases

| Phase | State | Evidence or blocker |
| --- | --- | --- |
| 0. Audit of three repositories | PASS | Prior evidence in the [plan](plan.md) |
| 1. Numeric contract | PASS | [numeric_contract.md](numeric_contract.md) |
| 2. Shared vectors | PASS | Generator check, independent recomputation, two locked snapshots |
| 3. C kernels on a PC | PASS | `results/host_*.json`, `results/negative_control.json` |
| 3. C++ kernels on a PC | PASS | cpp-dsp-showcase CTest: 18 tests each with MSVC, GCC, GCC with AVX2 and GCC with sanitizers |
| 4. RTL simulation | PASS | zynq-sdr-course `reports/fpga/fir-q15-stream-simulation.json` |
| 4. Questa simulation | BLOCKED | License error "Invalid host"; XSim was used |
| 4. Out-of-context routing | PASS for 15 of 18 variants | The parallel schedule misses 10 ns setup at 4, 31 and 127 taps; hold is not closed |
| 5. Firmware build | PASS | 216 MHz, 16 MHz, and 216 MHz with caches |
| 5. Emulated Cortex-M7 check | PASS | `results/emulated_m7_*.json` |
| 5. Run on STM32F767ZI | NOT RUN | Needs Flash approval; the board belongs to Experiment 004 |
| 6. CI on GitHub, embedded-dsp | PASS | [Run at 9c0e07c](https://github.com/Lay007/embedded-dsp/actions/runs/51021818391): host, firmware, study and cross-repository jobs |
| 6. CI on GitHub, zynq-sdr-course | PASS | [Run at 21db931](https://github.com/Lay007/zynq-sdr-course/actions/runs/51021885817): full Icarus simulation |
| 6. CI on GitHub, cpp-dsp-showcase | NOT RUN | Its workflows start only for `main` and pull requests; local results are in phase 3 |
| 6. Clang with sanitizers | PASS | CI job `host (clang-sanitizers)` in the same embedded-dsp run |
| 7. Report | PASS, without target timing | [report.md](report.md) |
| RTL on an FPGA board | PLANNED | Needs a wrapper with real I/O constraints |

## Resume

1. Run the host commands in the [guide](README.md#host-reproduction). All five CTest entries must pass.
2. Check the vector lock with `scripts/vectors.py --source`. It names the exact cpp-dsp-showcase commit.
3. All three `feat/exp005-bit-exact-fir` branches are on GitHub. Merge cpp-dsp-showcase first and keep commit d565299: the cross-repository CI job checks it out. After a squash or rebase, run `vectors.py --sync` for both snapshots before merging the other repositories.
4. Continue with the hardware tasks below.

On Windows, one Experiment 001 unit test compiles C code with `cl` and needs a Visual Studio developer shell. Its failure in an ordinary shell predates this experiment; all eight tests pass on Linux.

## Tasks that need hardware

| Task | Requirement | Acceptance |
| --- | --- | --- |
| Numeric checks on the board | Approval to change Flash, restorable Experiment 004 image | Same hashes as on the PC, 0 Q15 mismatches |
| Cycle benchmark | Same session | Float results agree with Experiment 001 before Q15 results are used |
| Cache variant | Separate build | Reported separately |
| FPGA board run | Board, wrapper, constraints with real I/O delays | Closed setup and hold; captured outputs equal the vectors |
| Power comparison | Current measurement on both boards | Same numeric contract and sample rate |

## Open questions

- Is the dual-MAC kernel close to CMSIS-DSP Q15 in cycles? Only a board run can tell.
- Should the shared contract move to ties to even? That would change existing C and C++ results and needs a separate decision.
- When should the pinned CMSIS-DSP 1.16.2 move to 1.18.0 or later? The `SMLALD` fallback is fixed there, but Experiments 001 and 005 would need new measurements.
