# Continuous integration

[Русский](ci_RU.md) · [Contributing](../CONTRIBUTING.md)

GitHub Actions runs on pushes, pull requests and manual dispatch with read-only repository permissions. CI checks software. There is no automated target Flash programming, release publication or deployment; physical execution requires a separately approved bench run.

| Workflow | Checks |
| --- | --- |
| [Documentation](../.github/workflows/docs.yml) | EN/RU pairs, local links and actionlint 1.7.12, with a pinned archive SHA-256 |
| [Experiment 000](../.github/workflows/bringup.yml) | UART tests, Ruff, four ARM builds: 16/216 MHz × constant/fixed PWM; failures do not cancel other matrix legs |
| [Experiment 001](../.github/workflows/fir.yml) | Frozen fixtures, analyzer tests, portable/CMSIS FIR with ASan/UBSan, ARM at 16/216 MHz |
| [Experiment 002](../.github/workflows/adc-dma.yml) | Ownership with ASan/UBSan, analyzer tests, Ruff, ARM build and DMA section listing |
| [Experiment 003](../.github/workflows/loopback.yml) | Frozen stimuli, analyzer tests, Ruff, baseline and rejection replay, regeneration and independent NumPy verification of 20 DSO-TC3 captures, ARM build and section listing |
| [Experiment 004](../.github/workflows/startup.yml) | Simulated power/RESET logging, original-target replay, retained pilot hashes/source archives and event-boundary regression tests |
| [Experiment 005](../.github/workflows/bit-exact-fir.yml) | Locked FIR vectors, five kernels with GCC, Clang and MSVC, sanitizers, negative control, ARM builds, emulated Cortex-M7 checks, rounding studies, mutation tests of the host code and of the benchmark firmware, repeated evaluation of the published board run on Linux and Windows, comparison with a fixed cpp-dsp-showcase commit |

Hosted ARM builds use Ubuntu 24.04's GCC/Newlib packages. These compatibility builds are distinct from the recorded ST toolchain used for hardware measurements. CMSIS/device revisions and archive hashes are fixed. Checkout and Python setup use their Node 24-based v6 editions. Binaries are inspected in build logs, not published as release artifacts.

## Failure reviewed on 2026-12-04

Remote `main` was `da4d212`: documentation and Experiments 001/002 passed, while [Experiment 000 failed](https://github.com/Lay007/embedded-dsp/actions/runs/47288019160). Packaged GCC 13.2.1 / Newlib 4.4 omitted `PRId64` even with `<inttypes.h>` included. A minimal printf example and the original firmware reproduced the error on WSL Ubuntu 24.04.

`smoke_report` uses `%lld` with explicit `long long` casts for Q63 results, retaining 64-bit decimal output without defining library-internal macros or narrowing values. The existing firmware matrix checks this regression. DSP, clocks, captured data and thresholds are unchanged. This updated Experiment 000 build was not flashed during the review.

Local checks passed: eight ARM configurations across Experiments 000..003, 33 Python tests on Windows and WSL, both sanitizer suites, retained Experiment 003 replay, Ruff, actionlint and documentation checks. Local PASS does not establish hosted PASS for an unpublished commit.

## Reproduction

Run commands from the linked workflows in their stated directories. See [Experiment 000](../experiments/000_bringup/README.md) for build/parser commands; later experiments have their own guides. `FETCHCONTENT_SOURCE_DIR_*` may point to local copies of the same pinned dependencies. Run `actionlint` at the repository root using the [official pinned release](https://github.com/rhysd/actionlint/releases/tag/v1.7.12); its Linux archive checksum is in `docs.yml`.

Offline replay writes into ignored `captures/ci-replay` and does not contact a board. After an approved push, inspect Actions for the exact pushed SHA. Re-running an older failed run tests older source, not a local fix.
