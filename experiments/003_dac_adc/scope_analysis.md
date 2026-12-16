# Final A/B/C/A2 analysis definitions

[Русский](scope_analysis_RU.md) · [Acquisition plan](scope_plan.md)

These definitions are recorded before implementing the final analysis. They supplement the already approved captures and do not change their contract, samples or PASS/FAIL. A, B, C and A2 mean `no_probe_before`, `ground_only`, `probe_battery`, `no_probe_after` in acquisition order. Retain all five repetitions; distinguish the first after power-up from repetitions 2..5.

## RMS, power and reversibility

Use the original signed affine-fit source residual from each intact 4096-sample case. The primary comparison window remains the pre-existing [1024,4096) window; also report complete-record statistics. Do not refit windows or remove samples from acceptance. For each window and run calculate `P = mean(residual^2)` in code² and `R = sqrt(P)` in codes. This is residual mean square, not electrical watts, calibrated noise or ADC SNR.

For repetitions 2..5 define each stage's representative power as the median of its four run powers and its corresponding RMS as `sqrt(median(P))`. Retain the ordinary median of run RMS separately: for four values it need not equal this power-equivalent RMS. Report individual powers and observed min/max; do not present them as confidence intervals.

Compare C/A, C/B, A2/C, A2/A and A2/B. Define `delta_R_dB = 20*log10(R_to/R_from)` and `delta_P_dB = 10*log10(P_to/P_from)` using the same representative power and its square-root RMS. These dB values must agree numerically. Also report signed differences in codes and code². Assess return relative to the observed original and ground-only ranges without inventing an equivalence threshold or significance claim. A single ordered cycle cannot separate all drift, order and power-cycle effects.

## Distribution and PSD

Keep each run's quantiles, absolute p95/p99, extrema and first-sample residual/squared-error share. Use one-code-wide common histogram bins and the arithmetic mean of the four individually normalized late-window histograms for stage figures. This is an average of empirical distributions, not proof that samples or runs are independent.

For each run use the same 3072-sample late window, remove its unweighted mean, apply a symmetric Hann window `w`, and zero-pad to 4096. Calculate the one-sided periodogram:

`S[k] = d[k] * abs(FFT(w * (e - mean(e))))^2 / (Fs * sum(w^2))`

Here `Fs=48000` nominal Hz; `d=1` at DC/Nyquist and 2 elsewhere. Units are code²/nominal Hz. Save all bins, FFT/window metadata and the integral `sum(S)*Fs/Nfft`. Check Parseval against `sum(w²*(e-mean(e))²)/sum(w²)`. This window-weighted, mean-removed power differs from the unwindowed `mean(e²)` above; do not substitute one for the other. Average the four run periodograms arithmetically for each stage. Use `10*log10(S/(1 code²/Hz))` only for display, retain linear PSD data and explicitly document any display floor. No calibrated physical-noise or independence claim follows.

## Reproduction and publication artifacts

Verify original raw/artifact hashes, rerun diagnostics from raw UART into fresh directories and compare deterministic numerical/CSV outputs. Preserve previous intermediate comparisons. Require all four stages and five recorded attempts per stage; fail explicitly on missing/corrupt numerical inputs rather than silently dropping them. Retain original acceptance failures and label incomplete evidence.

Export per-run and stage numerical JSON/CSV, PSD/histogram CSV, and publication figures in vector SVG/PDF plus PNG: complete capture order and power ratios, distributions/PSD, and first-step startup overlays for each configuration. Label nominal units, first-run separation and descriptive observed ranges. Record source/script/output hashes and plotting versions. Distinguish observed recovery and startup repeatability from hypotheses about probe loading, coupling, settling or conversion sequencing.
