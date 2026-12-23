# Experiment 005 status

[Русский](status_RU.md) · [Guide](README.md) · [Plan](plan.md) · [Report](report.md) · [Board plan](hardware_plan.md) · [Board results](board_results.md)

Updated 2026-12-23. The state is recorded here so that work can resume without other notes. PASS means executed with a passing result; NOT RUN means prepared but not executed. Building, simulation, emulation, routing and hardware are separate states.

## Next step

**Independent check of the [board results](board_results.md)**, then a decision about publishing the raw logs in `results/`.

- The board session of 2026-12-23 is complete: stages A to E passed and the Experiment 003 image is restored and started. The approval of that session is used up. Every new write to the Flash needs its own approval.
- The raw logs, `session.json`, summaries and `report.json` are kept only on the lab PC, in the directory `exp005-session` of the user profile and, without the ids of the hardware, in the ignored `captures/2026-12-23-board`. Publishing them has not been approved yet.
- An independent [regression review](report.md#regression-review-of-the-fourth-corrections) of `6512e7d` with Codex confirmed the corrections of D14 to D17 and found a remaining gap in D18. The gap is closed in `868c186`; that change was checked only by our own tests and by the session. No error message of the real programmer occurred there.
- Proposed follow-up experiment, not approved: test whether reading the code from Flash limits the kernels. Change one factor at a time: the inner loop of `c_q15` inside one 32-byte line, then the accelerator, then the caches. It needs its own plan before any code. `baseline.py` accepts neither variant.

## Decisions in force

| Decision | Reason | Details |
| --- | --- | --- |
| Reference contract: Q1.15, exact accumulator, one rounding with ties away from zero, then saturation | It was the contract of the existing C and C++ code and vectors. Ties to even has less bias but is not better in every respect | [contract](numeric_contract.md), [study](report.md#3-how-does-rounding-affect-bias-and-spectrum) |
| `arm_fir_q15` is compared with its own `floor` profile | It truncates, so equality with the reference is not expected | [CMSIS-DSP](report.md#cmsis-dsp) |
| 31 taps are padded to 32 for `arm_fir_q15`, the zero belongs to the oldest sample | The function needs an even number of taps | [contract](numeric_contract.md#cmsis-dsp-profile) |
| CMSIS-DSP stays at 1.16.2 | Same library as Experiment 001. Its C fallback of `SMLALD` is wrong on a PC, the instruction on the Cortex-M7 is not affected | [CMSIS-DSP](report.md#cmsis-dsp) |
| Vectors belong to cpp-dsp-showcase; this repository keeps a locked copy | One source of expected values | [README](README.md) |
| That the filter runs is shown by observing the original calls in the emulator | A hash shows only that the data are right, and a replay can take another path (M13, M14, M29) | [reviews](report.md#third-review) |
| On the board only bounds of the duration are checked | The board cannot observe itself without changing the measured code | [board plan](hardware_plan.md#plausibility-of-the-durations) |
| M27 stays a known limitation, M30 is refused | Observing all calls takes four times longer; SysTick is not modeled | [fourth review](report.md#fourth-review) |
| Limits of stage A are fixed before the measurement | They must not follow the results | [acceptance](hardware_plan.md#acceptance-of-stage-a) |

## Phases

| Phase | State | Evidence or blocker |
| --- | --- | --- |
| 0. Audit of three repositories | PASS | Prior evidence in the [plan](plan.md) |
| 1. Numeric contract | PASS | [numeric_contract.md](numeric_contract.md) |
| 2. Shared vectors | PASS | Generator check, independent recomputation, two locked snapshots |
| 3. C kernels on a PC | PASS | `results/host_*.json`, `results/negative_control.json` |
| 3. Mutation tests | PASS | C and tooling 40/40 `results/mutation.json`; C++ 5/5 in cpp-dsp-showcase; RTL 10/10 in zynq-sdr-course |
| 3. Broken benchmark images | PASS | 34 of 35 detected or refused in the emulator, 1 only by chance: `results/firmware_mutation.json` |
| 3. C++ kernels on a PC | PASS | cpp-dsp-showcase CTest: 18 tests each with MSVC, GCC, GCC with AVX2 and GCC with sanitizers |
| 4. RTL simulation | PASS | zynq-sdr-course `reports/fpga/fir-q15-stream-simulation.json` |
| 4. Randomized RTL scoreboard | PASS | Icarus, Verilator, XSim: `reports/fpga/fir-q15-stream-random*.json` |
| 4. Questa simulation | BLOCKED | License error "Invalid host"; XSim was used |
| 4. Out-of-context routing | PASS for 15 of 18 variants | The parallel schedule misses 10 ns setup at 4, 31 and 127 taps; hold is not closed |
| 5. Firmware build | PASS | 216 MHz, 16 MHz, and 216 MHz with caches |
| 5. Emulated Cortex-M7 check | PASS | `results/emulated_m7_*.json`, `results/emulated_board_image_*.json`, including the outputs and an execution trace of all 42 timed series; the unmodified 216 MHz board image is traced as well |
| 5. Board procedure with simulated tools | PASS | `scripts/test_board_session.py`, several simulated boards; the real programmer, port and board worked with it on 2026-12-23 |
| 5. Run on STM32F767ZI, 216 MHz, no caches | PASS | [Board results](board_results.md): stages A to E, three independent runs each, 0 Q15 mismatches; original image restored |
| 5. Run with caches on the board | NOT RUN | Separate series, needs a plan and an approval |
| 6. CI on GitHub, embedded-dsp | PASS | [Run 51261367818](https://github.com/Lay007/embedded-dsp/actions/runs/51261367818) on `f059639`: host with GCC, Clang, MSVC and sanitizers, injected defects, firmware builds, emulation, trace of the board image, broken benchmark images, board procedure in PowerShell 5.1 and 7, vectors |
| 6. CI on GitHub, zynq-sdr-course | PASS | [Run 51057902181](https://github.com/Lay007/zynq-sdr-course/actions/runs/51057902181) on `768905d`: directed set, randomized scoreboard and injected defects in Icarus |
| 6. CI on GitHub, cpp-dsp-showcase | NOT RUN | Its workflows start only for `main` and pull requests; local results are in phase 3 |
| 6. Clang with sanitizers | PASS | CI job `host (clang-sanitizers)` in the same embedded-dsp run |
| 7. Report | PASS, with target timing | [report.md](report.md), [board_results.md](board_results.md) |
| RTL on an FPGA board | PLANNED | Needs a complete design with a registered wrapper |

## Review corrections

The external review of `2cbc923` returned FIX, and so did the second one, of `ea08409`, the third one, of `e2ee206`, and the fourth one, of `7e9a10d`. Details are in the [report](report.md#independent-review).

| Finding | State | Regression test |
| --- | --- | --- |
| D1 exit code ignored | fixed | `AttemptTest`: exit code, crash, timeout, missing program, partial output |
| D2 one or three hashes accepted | fixed | `test_requires_exactly_two_equal_well_formed_hashes` |
| D3 old PASS summary | fixed | `test_no_stale_verdict_after_any_transition`, `test_command_line_agrees_with_the_api` |
| D4 aliasing violation in the benchmark | fixed | `sink_default`, `sink_O3` |
| D5 saturation count | fixed | `test_numeric_study.py` |
| D6 benchmark checksum the same with and without the measured calls | fixed, protocol 3 | `scripts/firmware_mutation.py`, `sink_default`, `test_hash_depends_on_the_timed_calls` |
| D7 impossible CMSIS probe counters | fixed | `test_probe_counters_must_equal_the_values_derived_from_the_vectors` |
| D8 failed frame hidden by formatting | fixed | `test_frames_of_a_board_capture`, `test_board_capture_stops_at_the_first_complete_frame` |
| D9 impossible program and mode | fixed | `test_only_existing_combinations_of_program_and_mode` |
| D10 stage A passed without measurements | fixed, registered raw logs | `SessionTest`, `test_one_session_from_stage_a_to_e` |
| D11 PASS without running the filter | fixed in the emulator; on a board only duration limits | `TraceTest`, M13 to M28 in `scripts/firmware_mutation.py` |
| D12 impossible values and durations | fixed | `test_every_field_is_checked`, `test_numbers_and_fields_that_json_would_accept`, `DurationTest` |
| D13 "same instructions in the timed interval" | statement corrected | `results/image_comparison.json` |
| D14 replayed calls took another path than the original ones | fixed, observed in the original run | `TraceTest`, M29 and M30 in `scripts/firmware_mutation.py` |
| D15 board procedure not bound to one device | fixed in the script; two limits in the [board plan](hardware_plan.md#procedure) | `scripts/test_board_session.py` with two simulated boards |
| D16 calendar change created independent runs | fixed, only board data prove a start | `SessionTest` |
| D17 list of sampled calls not checked | fixed, derived by the analyzer | `TraceTest` |
| D18 error messages with other spacing, and later without a colon, missed | fixed, with a time limit | `scripts/test_board_session.py` |
| M27, shortcut in a call outside the sample | KNOWN LIMITATION | found in about 1 of 100 images |
| Own finding: the `check` step accepted an image of an earlier commit | fixed, it builds first | `test_the_image_is_built_from_the_checked_commit` |
| Own findings on the CI runner: hashing failed with two PowerShell versions installed; two Flash dumps in one second, later in one millisecond, had one name; with a UTF-8 console PowerShell 5.1 sent a byte order mark as an answer to a question of the programmer | fixed | `scripts/test_board_session.py`, run in PowerShell 5.1 and 7 |
| Random RTL test never filled a long history | fixed | directed phase and mutant SV11 in zynq-sdr-course |
| "Less than 0.4 dB from 10 bits" | corrected | full grid in `results/rounding_study.json` |
| Other analyzer gaps, stale RTL report, tap placement | fixed | `EvidenceTest`, `tests/test_fir_q15_report.py` in zynq-sdr-course, `exp001` series |

Each of D1 to D12, D16 and D17 is also a mutant in `scripts/mutation_test.py`. The production RTL and all production kernels are unchanged, so routing was not repeated.

## Resume

1. Run the host commands in the [guide](README.md#host-reproduction). All seven CTest entries must pass.
2. Check the vector lock with `scripts/vectors.py --source`. It names the exact cpp-dsp-showcase commit.
3. All three `feat/exp005-bit-exact-fir` branches are on GitHub. Merge cpp-dsp-showcase first and keep commit d565299: the cross-repository CI job checks it out. After a squash or rebase, run `vectors.py --sync` for both snapshots before merging the other repositories.
4. Read the [board results](board_results.md), then continue with the next step above and the hardware tasks below.

On Windows, one Experiment 001 unit test compiles C code with `cl` and needs a Visual Studio developer shell. Its failure in an ordinary shell predates this experiment; all eight tests pass on Linux.

## Tasks that need hardware

| Task | Requirement | Acceptance |
| --- | --- | --- |
| Numeric checks on the board | Done on 2026-12-23 | Same hashes as on the PC, 0 Q15 mismatches: met |
| Cycle benchmark | Done on 2026-12-23 | `baseline.py` returns PASS for stage A before Q15 results are used: met |
| Code placement and Flash accelerator | Own plan and images, approval | Prediction written down before the measurement |
| Cache variant | Separate build | Reported separately |
| FPGA board run | Board, registered wrapper, no unconstrained paths | Closed setup and hold; captured outputs equal the vectors |
| Power comparison | Current measurement on both boards | Same numeric contract and sample rate |

## Open questions

- Does reading the code from Flash limit the kernels, as the [line count](board_results.md#why-the-kernels-differ-so-much) suggests? How do the ratios change with accelerator or caches?
- What repeats with a period of four calls in the dual-MAC kernel? The branch predictor is a candidate.
- How large is the spread for other positions of SysTick? RESET alone repeats the same one.
- Should the shared contract move to ties to even? The rounding study does not show it to be better in every respect. That would change existing C and C++ results and needs a separate decision.
- When should the pinned CMSIS-DSP 1.16.2 move to 1.18.0 or later? The `SMLALD` fallback is fixed there, but Experiments 001 and 005 would need new measurements.
