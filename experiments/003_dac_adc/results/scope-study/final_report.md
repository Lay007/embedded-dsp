# DSO-TC3 A/B/C/A2 study: final report

[Русский](final_report_RU.md) · [Stage-by-stage evidence](README.md) · [Acquisition plan](../../scope_plan.md) · [Analysis definitions](../../scope_analysis.md) · [Reproduction](../../scope_study.md)

The ordered four-stage cycle is complete: **20/20 TARGET PASS**, 60 case records, **245,760 ADC/FIR pairs**. The probe-connected stage has a larger residual than both initial controls; removing tip and ground reduces it below the initial control. This demonstrates recovery of the low-residual condition in this sequence, **not exact return to the original level or an established physical mechanism**. The historical 33..34-code failed repeat remains FAIL and is not replaced by this study.

Firmware, contract, frozen stimuli, original acceptance and the 32-code RMS gate were unchanged. Only existing UART `R` acquisitions were requested. No Flash, option bytes or ST-LINK firmware were programmed. The initial checkout was clean at `45745e5` on `main`. Study tools and evidence were uncommitted during capture.

## Conditions and evidence completeness

| Alias | Stage | Board connection beyond D24→D32 | Instrument conditions actually confirmed |
| --- | --- | --- | --- |
| A | `no_probe_before` | None | Completely disconnected; power/screen settings unknown |
| B | `ground_only` | Ground to CN10-27/GND, tip disconnected | Battery without USB/charger; screen settings unknown |
| C | `probe_battery` | Ground to CN10-27, tip to D24/CN7-17 | Battery, DC, ×1 menu, 1 V/div, 200 µs/div, Single, rising |
| A2 | `no_probe_after` | Tip and ground removed | Still on battery, same position/settings as C, no USB/charger |

NUCLEO-F767ZI retained **D24/CN7-17/PA4 → D32/CN10-29/PA0**, ST-LINK CN1 USB power, nominal 216 MHz/48 kHz and all original peripheral parameters. The manifests record a power cycle for each stage. For C and A2 the operator explicitly confirmed no intervening RESET or capture. The A confirmation note records wiring without a separate RESET statement. B required USB reconnection before VCP appeared; no `R` had been sent before reconnection. No intermediate RESET or wire change was requested within each five-run series. Connection JSON is saved in each stage/run, with unknown earlier settings preserved as unknown. Settings are operator reports; no screen photo or independent physical probe-attenuation verification exists.

Captures span 2026-12-16, 12:18–13:19 UTC, with gaps between stages. This is one ordered cycle, not a randomized or repeated crossover. A2 remaining lower than A is a visible limit on exact-return claims.

## Analysis and RMS/power results

Original acceptance retains all 4096 samples, with unchanged full-record numerical/source-fit checks and the frozen response-analysis windows. The primary supplementary comparison uses the pre-existing late window **1024..4095**, the same full-record affine source fit, and repetitions **2..5**. First runs after power-up remain separate. Complete-record metrics, all individual runs and original statuses are retained in [numerical results](final-analysis/final_analysis.json) and [run table](final-analysis/run_power.csv).

For residual `e`, `P=mean(e²)` in code² and `R=sqrt(P)` in codes. Stage power is the median of four individual run powers; the corresponding RMS below is `sqrt(median(P))`. This differs slightly from the ordinary median of four RMS values used in earlier interim reports. Both statistics remain available. These are residual mean squares, not watts or calibrated ADC noise.

| Late-window RMS, codes | A | B | C | A2 |
| --- | ---: | ---: | ---: | ---: |
| Step | 16.623 | 16.738 | 27.440 | 15.365 |
| 1 kHz | 17.140 | 17.004 | 27.822 | 15.833 |
| Two tones | 17.181 | 17.312 | 27.843 | 16.103 |

| Late-window median power, code² | A | B | C | A2 |
| --- | ---: | ---: | ---: | ---: |
| Step | 276.32 | 280.16 | 752.95 | 236.10 |
| 1 kHz | 293.79 | 289.14 | 774.05 | 250.70 |
| Two tones | 295.17 | 299.71 | 775.26 | 259.31 |

`ΔR_dB=20 log10(R_to/R_from)` and `ΔP_dB=10 log10(P_to/P_from)` give the same numerical change when `R²=P`. Thus the table reports both RMS change in dB and power change in dB, rather than applying 20 log to power. Signed linear differences and ratios are in [power_changes.csv](final-analysis/power_changes.csv).

| Comparison, dB | Step | 1 kHz | Two tones |
| --- | ---: | ---: | ---: |
| C/A | +4.354 | +4.207 | +4.194 |
| C/B | +4.294 | +4.277 | +4.127 |
| A2/C | -5.037 | -4.896 | -4.756 |
| A2/A | -0.683 | -0.689 | -0.563 |
| A2/B | -0.743 | -0.620 | -0.629 |

C/A corresponds to RMS ×1.621..1.651 and power ×2.626..2.725. A2/C corresponds to RMS ×0.560..0.578 and power ×0.314..0.334, a 66.6..68.6% reduction in residual mean square. A2's warm-run late RMS ranges are below A's observed ranges in every case; exact statistical equivalence to A has not been established. The increase disappears after disconnection, with an additional decrease relative to A that may include bench drift or other uncontrolled conditions.

![Capture order and power changes](final-analysis/rms_power.png)

[SVG](final-analysis/rms_power.svg) · [PDF](final-analysis/rms_power.pdf). Left: complete-record RMS for all 20 captures, circles mark the first after each power-up; the original limit remains 32. Right: late-window representative power relative to A, with observed four-run min/max, not confidence intervals. No new rejection threshold is introduced.

## A2 individual results

All five A2 runs pass original acceptance, 61,440 pairs, with zero registered acquisition/accounting errors. Actual [connection metadata](metadata/no_probe_after.json) was saved before the first command. No failed or partial capture occurred in this final stage; all earlier failures, including the historical scope record, remain retained.

| A2 run | Full step RMS | Full 1 kHz RMS | Full two-tone RMS | Step ADC[0] |
| --- | ---: | ---: | ---: | ---: |
| 1 after power-up | 18.2947 | 15.8513 | 16.0289 | 1636 |
| 2 | 15.7043 | 15.7237 | 16.1149 | 1046 |
| 3 | 15.3674 | 15.8585 | 15.9937 | 1038 |
| 4 | 15.3877 | 16.0243 | 15.9732 | 995 |
| 5 | 15.6351 | 15.8142 | 16.0851 | 1051 |

## Distributions, histograms and PSD

The broader bulk residual and larger tails observed in C shrink again in A2. Median per-run late-window absolute p95, codes:

| Case | A | B | C | A2 |
| --- | ---: | ---: | ---: | ---: |
| Step | 27.238 | 26.831 | 43.838 | 25.593 |
| 1 kHz | 28.170 | 27.846 | 45.076 | 27.046 |
| Two tones | 28.426 | 28.281 | 45.152 | 27.198 |

The figure uses the arithmetic mean of four individually normalized histograms with common one-code bins. Quantiles and extrema remain per run; averaging does not establish independent samples. The earlier amplitude-median comparison is preserved separately and is not relabelled as PSD.

For each 3072-sample late residual, subtract its mean, use symmetric Hann `w`, zero-pad to 4096 and calculate `S[k]=d[k]|FFT(w(e-mean(e)))|²/(48000 sum(w²))`, with `d=1` at DC/Nyquist and 2 elsewhere. Average the four **linear** periodograms for each stage. Units are code²/nominal Hz; display is dB relative to 1 code²/Hz. No voltage/frequency calibration, physical-noise or SNR claim follows. The display floor is 1e-15 code²/Hz and does not alter saved linear data.

![Mean empirical histograms and mean periodograms](final-analysis/distributions_psd.png)

[SVG](final-analysis/distributions_psd.svg) · [PDF](final-analysis/distributions_psd.pdf). C shows elevated PSD over a broad frequency range; A2 falls back to the low-residual group, slightly below initial controls overall. Individual finite-record maxima vary; the data do not establish a unique interference frequency or mechanism.

The integral of each PSD agrees with the Hann-weighted, mean-removed residual mean square by Parseval; maximum relative discrepancy over all 60 cases is **3.84e-14**, rounded upward. This weighted power is distinct from unwindowed `mean(e²)` used in the RMS/dB table. For reference, integrated stage mean PSDs in code² are:

| Case | A | B | C | A2 |
| --- | ---: | ---: | ---: | ---: |
| Step | 279.10 | 280.06 | 774.99 | 240.69 |
| 1 kHz | 294.55 | 288.13 | 790.45 | 253.66 |
| Two tones | 297.80 | 297.68 | 815.26 | 258.22 |

For display, each band averages 32 consecutive linear PSD bins, with 33 in the last band including Nyquist. The stage CSVs in `final-analysis` retain all 2049 mean PSD bins and the full histograms. All 60 individual PSDs can be regenerated from UART.

## First sample after power-up

The first step command is always 1024. The excursion occurs in all four configurations, including A2 after both scope contacts are removed:

| Stage | First ADC | Raw difference | Fitted residual, codes | Share of squared residual | RMS excluding sample 0, diagnostic only |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 1627 | +603 | +604.478 | 23.687% | 16.95494 |
| B | 1665 | +641 | +643.291 | 26.097% | 16.91686 |
| C | 1673 | +649 | +649.691 | 10.585% | 29.50813 |
| A2 | 1636 | +612 | +613.143 | 27.423% | 15.58759 |

No comparable approximately 600-code excursion appears in the first step sample of subsequent runs. A2's first step samples are 1636, 1046, 1038, 995, 1051. For the first UART run, the tone/two-tone cases begin later in that same session; their initial commands are 2048 and ADC pairs are A: 2072/2042, B: 2071/2057, C: 2027/2064, A2: 2069/2065. Thus the large excursion is associated with the first step acquisition after board power-up in these observations, not with every case start. This is an association, not a measured analog settling time or proof about the first ADC conversion.

![First-step startup overlays](final-analysis/startup.png)

[SVG](final-analysis/startup.svg) · [PDF](final-analysis/startup.pdf). Colored curves: first run after power-up. Grey curves: repetitions 2..5. Samples remain unchanged in every original acceptance calculation. C's elevated late residual remains after the single initial excursion is excluded diagnostically.

## Numerical filtering, hardware and interpretation

All **245,760 outputs** satisfy the independent FIR oracle against acquired ADC input, maximum absolute error **2.53071e-7**, rounded upward. All original ADC/DAC/DMA, ownership, sequence, guard and service checks pass; error counters are zero. This establishes numerical processing and reported acquisition integrity, not the accuracy of analog conversion.

Confirmed observations: C has higher RMS, broader distributions and higher broad-spectrum PSD than A/B; those increases disappear in A2; A2 is lower than A; cold first-step excursions persist in all configurations; FIR accuracy and registered hardware counters remain satisfactory; the old 33..34-code rejection was not reproduced. These statements concern this finite ordered cycle only.

Hypotheses, not established causes: probe input loading, capacitive coupling, changed electromagnetic pickup, reference/supply effects, DAC activation/settling, ADC first-conversion behavior or trigger/DMA startup ordering. The ground-only control does not reproduce C's residual, and the powered but disconnected instrument in A2 does not preserve the increase; neither observation uniquely identifies a mechanism. Four separate power cycles, sequential order, time gaps, unknown earlier screen/power settings, unverified physical attenuation/load and lack of an independent analog trace limit causal attribution. Do not interpret the unexplained A2/A decrease as a calibrated improvement.

## Reproduction and final audit

[Finalization script](../../scripts/finalize_scope_study.py) checks all four stage manifests and run artifacts, calculates powers/PSD and exports the publication figures. With `--replay`, all 20 raw UART captures were reanalyzed into fresh directories: **320/320 diagnostic JSON/CSV files matched byte-for-byte** on this Windows host. See [reproduction log](final-analysis/replay/reproduction.json), [complete final manifest](final-analysis/manifest.json) and [commands](../../scope_study.md). The [independent audit](../../audit.md) covers Windows and Linux replay, Git contents and metadata limits. The [original manifest](final-analysis/initial_manifest.json) covers the full local set before figure revisions. The following log predates commits and the audit rebuild.

The [audit log](final_audit.json) records 420 verified run-artifact hashes, 400 final-artifact hashes, 11 unchanged frozen files and 865 scanned text files at audit time, with no sensitive-pattern matches. It also confirms zero registered error counters and agreement of RMS/power dB formulas.

The [separate startup proposal](../../startup_plan.md) begins with repeated power/reset controls using existing firmware, then proposes isolated timing/state/input interventions under a new contract and separate Flash approval. No proposed phase has been implemented or measured.
