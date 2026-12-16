# DSO-TC3 supplementary study: evidence

[Русский](README_RU.md) · [Plan](../../scope_plan.md) · [Reproduction](../../scope_study.md) · [Original results](../README.md)

**The four-stage cycle is complete: 20/20 TARGET PASS.** The [final report](final_report.md) contains A2, recovery, RMS/power in dB, normalized PSD, publication figures and reproduction. The sections below preserve the earlier stage-by-stage chronology; intermediate references to pending stages describe those earlier points in time.

This report separates historical evidence, current repeated captures and pending physical stages. The original contract and source-stimulus fixtures are unchanged. No Flash, option bytes or ST-LINK firmware have been written during this study. Initial Git state was clean `main`, commit `45745e5`, equal to `origin/main` after fetch.

## Historical captures, recomputed offline

The original [baseline](../hardware/uart.ndjson) remains TARGET PASS; the [scope-connected repeat](../scope-01-rejected/uart.ndjson) remains TARGET FAIL. New diagnostic artifacts preserve complete residuals, histograms, spectra, startup samples and unchanged acceptance in [baseline diagnostics](historical-baseline/diagnostic.json) and [rejected diagnostics](historical-rejected/diagnostic.json).

| Record / case | Full RMS, codes | RMS excluding index 0, same fit | RMS samples 1024..4095 |
| --- | ---: | ---: | ---: |
| Baseline step | 19.47961 | 16.82895 | 16.69460 |
| Baseline 1 kHz | 17.09676 | 17.09875 | 17.07912 |
| Baseline two-tone | 17.35813 | 17.35628 | 17.29904 |
| Rejected step | 33.66089 | 33.65792 | 33.64474 |
| Rejected 1 kHz | 33.34423 | 33.34368 | 33.36011 |
| Rejected two-tone | 33.90853 | 33.90451 | 33.66902 |

Baseline step index 0 has DAC command **1024**, ADC **1650**, raw difference **+626 codes**, fitted residual **+628.08301 codes**. It contributes **25.38130%** of the full fitted squared residual. The next ADC code is 1025. All FIR outputs, including the response to this first input, remain numerically correct. Removing index 0 is diagnostic only; original acceptance includes it. Conversely, the rejected repeat's first step ADC code is 978 and contributes only 0.04203% of its squared residual. Its failure persists in the late window; it is not explained by the historical baseline outlier.

![Baseline step residual, startup, histogram and late-window spectrum](historical-baseline/step.png)

The existing `loopback_prepare()` disables/reconfigures DAC, preloads DHR=1024, enables ADC/DAC and waits at least two tick increments; `case_begin()` then exports register telemetry. `loopback_start()` sets CNT=ARR and enables TIM2, intending a DAC update before the first ADC compare. `loopback_stop()` disables DAC/ADC after each case. This source review establishes intended sequencing, not analog settling. Activation, first conversion and start ordering remain hypotheses; no firmware timing has been changed.

## Current physical stages

The operator confirmed the D24→D32 jumper and complete absence of DSO-TC3 board connections for the first control stage. [Actual metadata](metadata/no_probe_before.json) deliberately leaves scope power/settings unknown; the proposed battery/DC/×1/1 V/div/200 µs/div/Single/rising settings are recorded separately as planned. Actual settings were subsequently confirmed by the operator before the battery-probe stage, as recorded below. No screen photo has been received; external visual evidence remains unavailable.

The first control stage completed **5/5 TARGET PASS**, 61,440 ADC/FIR pairs, with unchanged acceptance. [Stage manifest](no_probe_before/stage.json) and [interim comparison](comparison-control/comparison.json) retain individual results. In acquisition order:

| Run | Step RMS | 1 kHz RMS | Two-tone RMS | First step ADC |
| --- | ---: | ---: | ---: | ---: |
| 1, after power-up | 19.4064 | 17.0504 | 17.0632 | 1627 |
| 2 | 16.6696 | 17.1799 | 17.1345 | 999 |
| 3 | 17.0096 | 17.0377 | 17.0047 | 1041 |
| 4 | 16.6662 | 16.9689 | 17.4427 | 1045 |
| 5 | 16.8081 | 17.1845 | 17.2437 | 1005 |

RMS is in ADC codes. The first run's step sample 0 has fitted residual +604.47754 codes and contributes 23.68710% of squared residual; excluding it gives 16.95494-code RMS with the same fit. Subsequent runs lack a comparable first-sample excursion. This supports an association with the first run after power-up; it does not identify the mechanism. Do not infer loading from the two historical records: their full instrument power and bench conditions were not confirmed.

### Ground only

The operator confirmed D24→D32 retained, only DSO-TC3 ground attached to CN10-27/GND, tip disconnected, instrument on battery without USB/charger and board powered through ST-LINK CN1. Initially Windows did not enumerate ST-LINK; after the operator checked/reconnected USB while retaining the analog connection, VCP appeared. No `R` had been sent before that reconnect. The first acquisition below is therefore the first commanded run after that power cycle. No reset or physical changes were requested between repetitions. [Actual metadata](metadata/ground_only.json) keeps unconfirmed screen settings null; the planned settings remain separate.

All **5/5 runs are TARGET PASS**, with 61,440 ADC/FIR pairs and zero registered acquisition/accounting errors. All 61,440 FIR outputs pass the independent numerical check; maximum absolute error is 2.32378e-7, rounded upward. All source lags are zero. Fitted gain spans 1.00208..1.00383, offset -6.69531..-2.60254 codes. Maximum service interval is 19,841 cycles, below the unchanged 288,000-cycle limit. [Stage manifest](ground_only/stage.json), [individual comparison rows](comparison-ground-only/comparison.csv) and [aggregate comparison](comparison-ground-only/comparison.json) retain the evidence. Each run retains UART, diagnostic JSON and hashes. See the [guide](../../scope_study.md) to regenerate CSVs and plots. No capture failed in this stage.

| Run | Step RMS | 1 kHz RMS | Two-tone RMS | First step ADC |
| --- | ---: | ---: | ---: | ---: |
| 1, after power-up | 19.6759 | 17.0025 | 17.3164 | 1665 |
| 2 | 16.7539 | 17.0092 | 17.5580 | 1048 |
| 3 | 16.8690 | 16.8906 | 17.3381 | 1015 |
| 4 | 16.8751 | 17.1355 | 17.1146 | 1016 |
| 5 | 16.7862 | 17.3224 | 17.3950 | 1042 |

**First run, analyzed separately:** step index 0 has command 1024, ADC 1665, raw difference +641 codes, fitted residual +643.29102 codes and 26.09668% of the full squared residual. Its full RMS is 19.67591 codes; excluding index 0 diagnostically gives 16.91686 codes with the same fit. Late-window RMS is 16.68169 codes. The large initial excursion does not recur in runs 2..5; their largest absolute residual across all cases is 36.48765 codes. All acceptance calculations retain sample 0.

![Ground-only first step: residual, startup, histogram and late-window spectrum](ground_only/run-001/step.png)

For repetitions 2..5, full-record RMS median [minimum, maximum], in ADC codes:

| Case | No probe before | Ground only |
| --- | ---: | ---: |
| Step | 16.73885 [16.66616, 17.00959] | 16.82757 [16.75388, 16.87507] |
| 1 kHz | 17.10884 [16.96888, 17.18454] | 17.07238 [16.89058, 17.32236] |
| Two tones | 17.18912 [17.00471, 17.44270] | 17.36653 [17.11462, 17.55804] |

The observed ranges overlap for all three cases. Ground-only did not reproduce the historical 33..34-code RMS failure in these five runs. The first-run outlier occurs with ground disconnected and connected, so ground attachment is not required for that observation. These are finite observations, not proof that ground has no effect or that a particular startup mechanism is established. Screen settings for this ground-only stage remain unconfirmed.

### Probe on battery

Before capture the operator explicitly confirmed the retained D24→D32 jumper, ground at CN10-27/GND, tip at D24/CN7-17, battery power without USB/charger, and actual settings **DC, ×1 in the instrument menu, 1 V/div, 200 µs/div, Single, rising edge**. Board power was disconnected before attaching the tip and restored; no RESET or capture had followed that power-up. These are operator-reported settings, not a photographed screen. Physical probe attenuation remains unverified. [Connection metadata](metadata/probe_battery.json) was saved before the first `R`.

All **5/5 runs are TARGET PASS**, 61,440 ADC/FIR pairs, with no capture, diagnostic or plotting failures. Every original RMS remains below 32 codes; the largest is 31.20206 in the first step record. Thus the historical 33..34-code RMS rejection was **not reproduced** in this series, although residuals increased substantially relative to both controls. [Stage manifest](probe_battery/stage.json), [individual comparison](comparison-probe-battery/comparison.csv) and [aggregate comparison](comparison-probe-battery/comparison.json) retain all runs and identify the final disconnected control as pending.

| Run | Step RMS | 1 kHz RMS | Two-tone RMS | First step ADC |
| --- | ---: | ---: | ---: | ---: |
| 1, after power-up | 31.2021 | 29.6265 | 27.8034 | 1673 |
| 2 | 27.5017 | 27.5825 | 27.8872 | 1002 |
| 3 | 27.2895 | 27.6572 | 27.6605 | 1089 |
| 4 | 27.3003 | 27.8239 | 27.8494 | 1068 |
| 5 | 28.9126 | 30.0293 | 30.2928 | 1053 |

Full-record RMS medians over repetitions 2..5, in ADC codes:

| Case | No probe before | Ground only | Probe on battery |
| --- | ---: | ---: | ---: |
| Step | 16.73885 | 16.82757 | 27.40098 |
| 1 kHz | 17.10884 | 17.07238 | 27.74058 |
| Two tones | 17.18912 | 17.36653 | 27.86827 |

**Startup:** first step sample 0 is ADC **1673** for command **1024**, raw difference +649 codes, fitted residual +649.69141 codes, accounting for 10.58492% of squared residual. Diagnostic RMS excluding it is 29.50813 codes versus full RMS 31.20206; late RMS is 29.62040. The large first sample therefore recurs after power-up with the probe, while the elevated late residual is not explained by that single sample. Subsequent first samples are listed above; none has a comparable approximately 650-code excursion. All original acceptance calculations retain sample 0.

**Distribution:** the late-window residual is broader, with larger tails. For repetitions 2..5, medians of each run's 95th percentile of absolute residual are:

| Case | No probe before | Ground only | Probe on battery |
| --- | ---: | ---: | ---: |
| Step | 27.23763 | 26.83057 | 43.83773 |
| 1 kHz | 28.17024 | 27.84554 | 45.07603 |
| Two tones | 28.42593 | 28.28052 | 45.15203 |

These use samples 1024..4095 and the unchanged full-record fit, not refitted or pooled data. Across probe repetitions 2..5 the largest absolute residual is 131.69457 codes, compared with 36.48765 in ground-only repetitions 2..5. This largest excursion is distinct from both the bulk distribution and the cold first sample. Per-run quantiles/extrema are retained in [distribution/spectrum diagnostics](distribution-spectrum-comparison/residual_comparison.json).

**Spectrum:** the figure shows a broad increase in pointwise median spectral amplitude, rather than explaining the extra residual by a single common largest bin. The largest bin's frequency varies between runs and cases; all per-run peaks remain in diagnostics. For a compact descriptive comparison, the median over non-DC/non-Nyquist bins of the pointwise median amplitude across repetitions 2..5 is:

| Case | No probe before | Ground only | Probe on battery |
| --- | ---: | ---: | ---: |
| Step | 0.61345 | 0.61845 | 1.04385 |
| 1 kHz | 0.64015 | 0.63363 | 1.03954 |
| Two tones | 0.64650 | 0.64014 | 1.05188 |

Units are peak-amplitude codes for the same late-window Hann transform. This scalar and the median curves are descriptive; they are not SNR, PSD, calibrated noise, a significance test or the spectrum of one physical record. Median histogram curves may hide rare excursions. [Comparison script](../../scripts/compare_scope_residuals.py) and [artifact/source hashes](distribution-spectrum-comparison/manifest.json) make this calculation reproducible.

![Late-window distribution and spectrum comparison, repetitions 2..5](distribution-spectrum-comparison/residual_comparison.png)

**FIR and hardware:** all 61,440 FIR outputs pass the unchanged independent numerical oracle; maximum absolute error is 2.43974e-7, rounded upward. Every registered ADC/DAC/DMA, ownership/accounting, sequence, guard and service-deadline check passes with zero error counters. All source-fit lags are zero, gains 1.00190..1.00459 and offsets -8.32090..-2.48655 codes. The maximum service interval is 19,833 cycles, below 288,000. Increased analog source residual has not broken numerical filtering or produced a registered acquisition error.

At the completion of C the increase accompanied the probe-connected condition and `no_probe_after` was pending. The [completed final analysis](final_report.md) now records its disappearance in A2 and the remaining drift/mechanism limitations. Earlier control screen settings and historical rejected-run power/settings remain unknown; they must not be retrospectively replaced by this stage's confirmed settings. The evidence does not establish the physical mechanism or explain the exact difference from the old 33..34-code rejection.

## Verification and limits

Eighteen host tests, Ruff and frozen contract/generator/stimulus verification passed during the ground-only stage. Tests cover FFT normalization, retained baseline/rejection, malformed/partial data, interrupted capture, failure continuation, no overwrite, actual battery confirmation and exclusion of MODEL from live TARGET evidence. All 105 ground-only run artifact hashes were checked, and first/subsequent step figures were visually inspected. Documentation and diff checks passed after updating this report. The contract, stimuli, firmware sources and original acceptance analyzer remain byte-for-byte identical to HEAD. No scope image has yet been received. Nominal code/frequency units, shared references and finite repeated bursts do not establish calibrated noise, ENOB/THD/SNR, absolute frequency or a causal mechanism.

After the probe series, 21 host tests passed, adding checks of interpolated quantiles, separate first/subsequent comparison, retention of failed-run status, source-artifact integrity and overwrite rejection. Ruff passed after removing an unused test import. All 105 probe run artifact hashes were verified; the comparison figure was visually inspected. Raw captures and existing run artifacts were not edited. No Flash, firmware, contract, stimuli or original acceptance changes were made.
