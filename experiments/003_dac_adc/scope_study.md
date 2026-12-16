# DSO-TC3 capture and diagnostic guide

[Русский](scope_study_RU.md) · [Plan](scope_plan.md) · [Results](results/scope-study/README.md)

The completed four-stage results are in the [final report](results/scope-study/final_report.md). [Final analysis definitions](scope_analysis.md) specify RMS/power in dB, normalized PSD and first-run separation. [A separate startup proposal](startup_plan.md) is planned work, not an implementation.

The existing Experiment 003 firmware must already be running. These commands only send UART `R`; no programmer or debugger is involved. Host tests use the standard library; live capture needs the existing pyserial requirement. Optional figures use the existing `requirements-plots.txt`. See [Experiment 000](../000_bringup/README.md#experiment-003-host-checks) for parser tests. Replace COMx with the actual VCP port.

Run one stage at a time after the operator follows the printed instruction. The four identifiers, in order, are `no_probe_before`, `ground_only`, `probe_battery`, `no_probe_after`. Each stage requires a fresh connection JSON with the actual conditions; use the [initial confirmed metadata](results/scope-study/metadata/no_probe_before.json) as a schema example, not as confirmation for a new session. Keep unknown actual settings null and planned settings in a separate field. For connected stages record `scope_power="battery"` and `scope_usb_connected=false` only after operator confirmation. The expected loopback, tip, ground and power strings are checked by the script.

```powershell
python experiments/003_dac_adc/scripts/repeat_scope.py capture --port COMx --stage no_probe_before --connection path/to/actual-connection.json --output experiments/003_dac_adc/captures/study/no_probe_before --repeats 5 --plots
```

The prompt requires typing the stage identifier after checking the connection. An agent may use `--confirmed-connection no_probe_before` only after explicit confirmation in the current session. Reusing a destination is rejected. Exit code 1 indicates a failed or interrupted capture, even if all files were saved. Individual failures do not stop later repetitions. Ctrl+C during reception retains the partial run and stops the series. Do not reset between repetitions. Timeout is 120 seconds per attempt; a one-second host delay separates attempts.

Each run saves `uart.ndjson` while receiving; `run.json` contains connection, UTC times, errors, source/contract/stimulus hashes and hashes of generated artifacts. `diagnostic.json` preserves whole-session frozen acceptance, per-case acceptance and independent FIR checks. Each complete case also gets residual, first-64-sample, histogram and two spectrum CSVs, plus an optional figure. A corrupt/incomplete case has an explicit diagnostic issue; complete other cases can still be inspected. A diagnostic case never substitutes for whole-session acceptance. Source identity is limited to UART hashes; this study does not read back Flash or establish a new ELF identity.

Offline diagnosis, including rejected captures:

```powershell
python experiments/003_dac_adc/scripts/diagnose_scope.py --input experiments/003_dac_adc/results/hardware/uart.ndjson --output experiments/003_dac_adc/captures/baseline-diagnostic --plots
python experiments/003_dac_adc/scripts/diagnose_scope.py --input experiments/003_dac_adc/results/scope-01-rejected/uart.ndjson --output experiments/003_dac_adc/captures/rejected-diagnostic --plots
```

The signed analog residual is `ADC[n] - (gain * DAC[n-lag] + offset)`, with the same lag search/full-record least-squares fit as original acceptance. Histogram bins are [integer, integer+1). Startup/window and excluding-index-0 statistics reuse that fit. FIR numerical error instead compares MCU output with an independent convolution of the measured ADC input. These two errors have different units and meanings.

Spectrum CSVs contain one-sided peak amplitude in codes at nominal frequencies. The symmetric Hann window and mean subtraction apply to the entire available fitted residual or samples 1024..4095; zero padding reaches the next power of two. Normalization divides by the window sum and doubles all bins except DC/Nyquist. The metadata records actual analyzed lengths and boundaries, including lag edge exclusions. Padding interpolates bins; it does not improve independent spectral resolution. Figures show the analysis-window spectrum, full histogram and full/startup time records. No calibrated noise/SNR claim follows.

After each stage, or after all four, compare the stage directories in acquisition order:

```powershell
python experiments/003_dac_adc/scripts/repeat_scope.py compare --stages experiments/003_dac_adc/captures/study/no_probe_before experiments/003_dac_adc/captures/study/ground_only experiments/003_dac_adc/captures/study/probe_battery experiments/003_dac_adc/captures/study/no_probe_after --output experiments/003_dac_adc/captures/study/comparison
```

For an interim comparison pass only completed stage directories. `comparison.json` lists pending stages and excludes MODEL/unknown evidence. `comparison.csv` retains individual cases including failed target runs; aggregate min/median/max distinguish first and subsequent repetitions. Review the return control before interpreting probe loading. Do not treat consecutive records or FFT bins as independent statistical replicates.

To compare distribution and spectrum after the first three stages:

```powershell
python experiments/003_dac_adc/scripts/compare_scope_residuals.py --stages experiments/003_dac_adc/captures/study/no_probe_before experiments/003_dac_adc/captures/study/ground_only experiments/003_dac_adc/captures/study/probe_battery --output experiments/003_dac_adc/captures/study/distribution-spectrum --plots
```

This tool verifies each run's artifact hashes and requires intact TARGET diagnostics. It retains failed acceptance results rather than excluding them. All distribution metrics use samples 1024..4095 with the original full-record fit; first runs and repetitions 2..5 remain separate. Quantiles use linear interpolation at `(N-1)*p`. The CSVs and figure show pointwise median bin fractions and spectral amplitudes across repetitions 2..5, without pooling samples. These descriptive medians are not the probability distribution or spectrum of one physical record; rare excursions may disappear from the median curve. Per-run quantiles, extrema and spectral peaks remain in JSON and original diagnostics. The output manifest records source and generated artifact hashes. A new destination is required.

Final reproduction from the retained four stages, without accessing the board:

```powershell
python experiments/003_dac_adc/scripts/finalize_scope_study.py --stages experiments/003_dac_adc/results/scope-study/no_probe_before experiments/003_dac_adc/results/scope-study/ground_only experiments/003_dac_adc/results/scope-study/probe_battery experiments/003_dac_adc/results/scope-study/no_probe_after --output experiments/003_dac_adc/captures/final-reproduction --plots --regenerate
```

Use `--regenerate` for the retained stages. It rebuilds CSVs from UART, checks hashes of available artifacts, original analyzer statuses and byte identity of residual, startup and histogram CSVs. Byte differences in diagnostic JSON and amplitude spectra are reported in `replay/reproduction.json`. Run the [NumPy audit](../000_bringup/README.md#experiment-003-host-checks) for numerical verification. Plots are optional. Choose a fresh output directory on every invocation.

For strict verification replace `--regenerate` with `--replay`. Any difference from the original 320 file hashes fails the command. Windows Python 3.13.17 matched all 320. WSL Python 3.12.3 differed in the last digits of 140 files. The [audit](audit.md) documents numerical verification on both platforms. Without either flag the finalizer needs full local capture directories, as does the interim `compare_scope_residuals.py` tool.

Git retains all UART data, manifests, diagnostic JSON, summary tables and selected figures. Reproduction writes time series, histograms and amplitude spectra under `replay/<stage>/run-NNN` and 60 individual PSDs at the output root. For a single run's plots pass its UART to `diagnose_scope.py` with `--plots`. Input directories are never overwritten.
