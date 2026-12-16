# Experiment 003 engineering audit

[Русский](audit_RU.md) · [Experiment](README.md) · [DSO-TC3 report](results/scope-study/final_report.md) · [Reproduction](scope_study.md)

## Confirmed results

The original [plan](plan.md) and [contract](contract.json) date to `3c50d6a`. The contract matches that revision. Firmware, build configuration, stimulus data, FIR fixtures and acceptance code are unchanged from the pre-study base `45745e5`. The earlier `89ab461` change added host RESET capture support. Both historical UART and source manifests match their respective capture commits and list the same ELF digest. The actual jumper used ST Zio access to the planned PA4 and PA0. The [study plan](scope_plan.md) and [analysis definitions](scope_analysis.md) have separate bilingual records. Commit order alone cannot date uncommitted bench work.

The baseline passes. The earlier [rejected repeat](results/scope-01-rejected/uart.ndjson) still fails the 32-code limit at 33.6609, 33.3442 and 33.9085 codes. All 20 later TARGET runs pass, with zero reported acquisition errors and 245,760 FIR outputs within the original tolerance. Peak absolute error was below 2.531e-7. No target programming or new bench measurement took place during this audit.

The [independent NumPy calculation](scripts/audit_scope.py) decodes UART words, performs direct convolution and selects a lag using integer sums of products for the affine fit. All observed lags are zero. It checks time records, extrema, absolute p95, first-sample contribution, linear spectra, periodograms, group summaries and ratios. See [local commands](../000_bringup/README.md#experiment-003-host-checks).

For samples 1024..4095 of runs 2..5, the stage statistic is `P = median(mean(e²) per run)` and `R = sqrt(P)`. The ordinary median of four RMS values is retained separately. The two expressions `10 log10(P₂/P₁)` and `20 log10(R₂/R₁)` agree. C/A is +4.19..+4.35 dB. A2/C is −5.04..−4.76 dB. A2/A is −0.69..−0.56 dB. A2 lies below A for every signal, including the observed ranges. The excess disappeared in this sequence. Exact return and statistical equivalence remain unproved.

The mean linear one-sided PSD uses a symmetric Hann window after mean removal. Its integral agrees with window-weighted mean square within 3.84e-14 relative error in the retained analysis. Unweighted mean square drives the dB comparison. Each signal has higher C density than A, B and A2 in all 64 displayed bands. Individual bins overlap. For example C exceeds A in 1876, 1858 and 1884 of 2049 bins for step, 1 kHz and two tones. These are descriptive counts. The plots now show the last histogram interval, separate overlapping range bars and average linear PSD before converting bands to dB. Full-resolution data remain available.

## Reproduction and storage

- Windows Python 3.13.17 reproduced 320/320 numerical files byte for byte from a compact checkout. WSL Python 3.12.3 matched 180. Differences affected 20 JSON files and 120 amplitude-spectrum CSVs. The largest observed absolute change was below 1.93e-15. Strict `--replay` still fails on these differences.
- Both hosts passed 30 unit tests and the independent audit. The cross-host JSON check allows 1e-12 absolute difference for floats. Independent NumPy arrays use 1e-11 absolute and relative tolerance. These checks compare host calculations only. The analyzer retains every original gate. Local checks also covered generator hashes, Ruff and an offline WSL ARM rebuild with ELF section inspection. Hosted verification belongs to the exact pushed revision in [Actions](https://github.com/Lay007/embedded-dsp/actions).
- Before publication the full local study was about 67.6 MiB. The tracked study is about 9.8 MiB. All original captures, statuses, diagnostics, provenance, summary CSVs and publication figures are retained. Repeated small configuration and version files preserve each run's context. Git shares identical blobs. Regenerable per-run CSVs, most run plots, duplicate historical UART and replay copies stay local. The [initial manifest](results/scope-study/final-analysis/initial_manifest.json) describes the original full output. The [publication manifest](results/scope-study/final-analysis/manifest.json) covers the selected final assets. Git attributes preserve nested CSV, UART and figure bytes.
- The finalizer now rejects reused run directories, mismatched repetitions, overlapping times and missing numerical hash entries. Numeric replay requires 16 files per run. Failed attempts keep their statuses. The interim comparison cannot label excluded evidence as a complete cycle.

## Limitations and open questions

The plan asked for constant instrument conditions. A lacks confirmed scope power and settings. B lacks screen settings. Physical attenuation, screen photographs and independent analog timing are unavailable. C and A2 have explicit operator confirmation about RESET. For A the power-cycle flag is present but the note only describes wiring. B involved a USB reconnect before the first command. The firmware reads `reset_flags` once at boot. All 20 records contain `0x0E000000`, which cannot identify command order. No Flash readback established firmware identity during the study.

All capture trees were dirty. The source snapshot at `3653e6d` matches B/C/A2. For A the recorded hashes of `repeat_scope.py` and `test_scope.py` differ and their earlier versions and Python version are unavailable. The diagnostic and acceptance sources match. Current tools can reproduce the data processing. The exact original capture environment for A remains unresolved.

At command 1024 the baseline starts at ADC 1650 then 1025. Its first fitted residual is +628.083 codes, 25.3813% of squared residual. The four first runs start at 1627, 1665, 1673 and 1636. Later runs start at 995..1089. Nothing was removed from acceptance. The elevated C residual persists in the late window. Step always comes first, so stimulus and order are confounded. One ordered cycle cannot separate probe loading, drift, power cycling, supply effects or timing. FIR accuracy provides no analog calibration.

## Next steps

The [startup proposal](startup_plan.md) is suitable for protocol design. Before phase I, check whether the single ready frame is observable through CN1 power cycling and freeze command delays and event order. Compare first versus later commands within each event and keep power and RESET groups separate. Any timing or source intervention needs a new contract and separate Flash authorization. A further loading study should repeat balanced connection orders with recorded settings and time-matched controls. Neither study has started.
