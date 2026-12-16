# Experiment 003 supplementary plan: DSO-TC3 loading

[Русский](scope_plan_RU.md) · [Experiment](README.md) · [Frozen contract](contract.json)

## Question and hypotheses

Does attaching the DSO-TC3 ground and probe change the source-to-ADC residual reproducibly? Does the first step sample recur after cold power-up and subsequent UART runs? H1: ground-only and probe loading can change the residual distribution or spectrum. H2: the first-sample excursion is a startup effect distinct from steady-state variation. H3: a final disconnected control returns towards the initial distribution. These are hypotheses, not established causes.

The original contract, firmware, frozen stimuli and acceptance remain unchanged. Every run uses the existing UART `R` command and all three 4096-sample bursts at nominal 48 kHz. No Flash, option-byte, ST-LINK firmware or target register writes are part of this study. Do not repair samples, discard failed attempts or relax the 32-code source-fit RMS limit.

## Fixed setup, connections and operator instructions

Keep NUCLEO-F767ZI powered through ST-LINK CN1 USB, the same host/cable and the **CN7-17 / D24 (PA4) → CN10-29 / D32 (PA0)** jumper throughout. Ground access is **CN10-27 / GND**, as already specified in the experiment entry. Verify connector marking before touching contacts. Disconnect board USB before each connection change; reconnect only after inspection. This introduces a power cycle per stage, which must be considered when interpreting the first run. Never connect a scope signal output or a supply pin to the loopback.

Run five repetitions per stage in this order, without resetting or moving wires between repetitions. Retain the first run separately from repetitions 2..5. Keep the DSO-TC3 on battery, disconnected from USB/charging and other leads in all stages, at the same location and settings. Record actual probe attenuation, input coupling, vertical/time scales, trigger, instrument power, jumper, ground/tip endpoints, board power, operator notes and power-cycle status before acquisition. Unknown historical settings stay unknown. Battery-only operation is a control condition, not proof of galvanic isolation.

| Stage | Exact operator instruction after disconnecting board USB |
| --- | --- |
| `no_probe_before` | Leave D24→D32 intact. Remove both probe tip and ground clip from the board. Keep the disconnected tip insulated. Reconnect ST-LINK CN1 USB. |
| `ground_only` | Leave D24→D32 intact. Attach only DSO-TC3 ground to CN10-27 / GND. Leave the probe tip disconnected and insulated. Reconnect ST-LINK CN1 USB. |
| `probe_battery` | Leave D24→D32 and ground on CN10-27 intact. Attach the probe tip to CN7-17 / D24. Confirm DSO-TC3 battery power with no USB/charger. Reconnect ST-LINK CN1 USB. |
| `no_probe_after` | Leave D24→D32 intact. Remove tip from D24 and ground clip from CN10-27. Keep the disconnected tip insulated. Reconnect ST-LINK CN1 USB. |

Print the applicable instruction and obtain operator confirmation before each stage. A stage command never changes physical connections automatically. Use the same declared settings for ground-only and probe stages. Any deviation becomes a new recorded condition, not an unrecorded retry.

## Procedure and evidence

1. Fetch Git and record commit, dirty state, script/contract/stimulus hashes. Check the retained baseline and rejected repeat offline first. Record firmware identity as declared by the existing protocol; a local ELF hash alone cannot establish current Flash contents.
2. Save the actual operator-confirmed connection metadata and UTC start before each run. Create new directories exclusively; never overwrite. Stream original UART bytes to disk while receiving. Preserve incomplete, malformed, timed-out and interrupted runs with their error and provenance.
3. Run five captures automatically per confirmed stage. Record raw data, unchanged whole-session acceptance, per-case diagnostics and UTC completion, including failures. Continue after a rejected acquisition; stop on operator interruption. No automatic reset or first-sample exclusion is allowed.
4. For each complete case, fit the original affine source model at the original lag candidates. Save signed residuals, RMS, mean, standard deviation, code-bin histogram, minimum/maximum and largest deviations with indices. Keep analog source residual separate from the FIR numerical error against recorded ADC codes.
5. Analyze startup windows [0,1), [1,8), [8,32), [32,64), [64,256), [256,1024), [1024,4096), plus the step edge neighborhood. Window RMS uses the same full-record fit, without refitting. Report RMS excluding index 0 and its fraction of total squared residual, for diagnosis only. Save the first 64 commanded/ADC/residual samples. Do not claim an analog settling time from this record alone.
6. Compute a Hann-windowed, mean-removed, one-sided amplitude spectrum of the full residual and the contract analysis window, zero-padding to the next power of two. Record window length, FFT length, coherent-gain normalization and nominal frequency bins. Export all bins and optional figures. This is not calibrated noise, ENOB, THD or SNR.
7. Compare all individual results and stage median/min/max of RMS, startup and largest-error metrics; compare first and subsequent repetitions and the final disconnected control. Show failed counts. Do not pool samples or infer statistical independence from successive bursts. A single A/B/C/A cycle can suggest loading or drift, not establish causation.

## First baseline step sample

Independently inspect the retained baseline for command 1024 / ADC 1650 at index 0, subsequent samples, squared-error share, and FIR consistency. Review the existing prepare/start sequence without changing firmware. Candidate explanations include DAC output activation/settling, first ADC conversion behavior and acquisition sequencing. Protocol data alone cannot distinguish them. Repetition and a separately supplied scope image may narrow the hypotheses; changing timing or warmup requires a future plan and separate Flash approval.

## Acceptance and limits

Every run retains the original PASS/FAIL from the existing analyzer and frozen contract. Diagnostic completeness means all requested artifacts exist for valid full cases and every failed/partial attempt has raw bytes plus an explicit error; it does not make a failed run pass. Report any missing stage as pending. A loading conclusion requires repeated differences and assessment of the final control, startup, power cycles and bench drift. No new analog acceptance threshold is introduced.

This file records planned work before implementation. Results belong in a separate bilingual report. Physical measurements and actual instrument settings remain pending until operator confirmation and acquisition.
