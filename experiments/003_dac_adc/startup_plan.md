# Proposal: a separate DAC/ADC startup investigation

[Русский](startup_plan_RU.md) · [Current study](results/scope-study/README.md)

**PROPOSED, NOT IMPLEMENTED OR MEASURED.** This is a proposal for a separate experiment with its own identifier, configuration and acceptance. It neither revises Experiment 003's contract nor authorizes Flash programming. Its first phase can reuse current firmware; any later firmware variant requires a concrete reviewed build and separate Flash approval.

## Engineering question and competing hypotheses

Why does the first step ADC sample after board power-up exceed command 1024 by hundreds of codes, while subsequent UART acquisitions lack a comparable excursion? Is the effect linked to DAC activation/previous output state, the first ADC conversion, or trigger/DMA sequencing?

- H-DAC: the analog node depends on DAC activation, previous output and the interval to the first conversion.
- H-ADC: the first conversion after enabling/resetting ADC differs even when the analog input is already stable.
- H-sequence: trigger order, source indexing or the first DMA transfer differs from the intended sample sequence.
- H-bench: supply/reference or measurement loading contributes to the observed startup record.

These hypotheses may coexist. A firmware delay sweep alone cannot identify the analog mechanism; discarding sample 0 cannot test it. Digital FIR agreement only establishes processing of the acquired ADC codes.

## Fixed configuration and stimuli

Use the same NUCLEO-F767ZI, host/cable, nominal 216 MHz core and 48 kHz sample rate, external D24/CN7-17 → D32/CN10-29 jumper, common board ground and original three stimuli for phase I. Keep scope tip and ground disconnected, scope position and power fixed, and retain all 4096 ADC/FIR pairs. Keep the original firmware, immutable fixtures and 003 PASS/FAIL for phase I.

For proposed phase II, freeze a separate contract before implementation. Keep all non-varied timing, ADC acquisition cycles, references, DMA mapping and arithmetic fixed. Use constant codes 1024 and 3072, then the original step, without exceeding the verified input range. Record the true intervals between DAC/ADC enabling, first source event and first conversion using DWT/trigger markers. The current 2-tick software wait does not by itself define that interval: UART `case_begin()` export occurs before timer start. Separate UART export from the measured timing in the new experiment and document this difference explicitly.

## Phase I: existing firmware, no Flash change

1. Ten operator-controlled board power cycles, each followed by three complete `R` runs without intervening RESET. Record ready frame, power-off/on times, command times, first sample of each case, first 64 samples, full and late statistics, counters and manifests. Use a fixed operator wait protocol, declared before starting, and retain actual timestamps.
2. Ten manual RESET cycles without a board power cycle, each followed by three `R` runs. Arm the host before RESET and retain fresh readiness. Distinguish reset from power cycling and distinguish first from second/third command.
3. Keep the same analog wiring throughout. Alternate blocks of power-cycle and reset trials in a predeclared schedule to expose order/drift, and retain unsuccessful sessions as separate attempts. No automatic selection of favorable records.

This phase tests repeatability and reset association. It cannot separate DAC output settling from first ADC conversion behavior.

### Checks before acquisition

One power cycle or RESET is the replication unit. For each event retain three step differences `dᵢ = ADCᵢ[0] − 1024`. Use `d₁ − (d₂ + d₃)/2` as the primary within-event contrast. Show every contrast, median and range separately for power cycles and RESET. Three commands share one event. Freeze off time, command delay, pre-RESET state and block order in advance. Ten events of each kind form a descriptive series.

Firmware emits `ready` once at startup. After CN1 disconnection the VCP may become available too late to observe that frame. Check observability for both startup types in separate pilot attempts. If readiness is missed, retain the failure and stop the series pending a revised logging method. Pressing RESET after power-up changes the condition. Firmware reads `reset_flags` once in `main()` and repeats it across responses. Command order needs an independent operator and host log.

## Phase II: isolated interventions, only after a new plan/build approval

Use one-factor variants rather than changing all startup conditions together:

| Intervention | Fixed controls | Discriminating evidence and limits |
| --- | --- | --- |
| Sweep measured enable-to-start dwell, proposed 0.1/1/10 ms | Same source, ADC timing and trigger offset | Dependence on dwell supports a startup-time association; does not identify DAC versus ADC alone |
| Precondition the previous DAC state at low versus high code | Same subsequent command 1024 and measured dwell | Dependence on preceding code supports state dependence; register and analog records are both needed |
| Retain the first conversion and explicitly tag additional warmup conversions | Stable input; identical exported sampling times after warmup | Compare the retained first conversions directly; never remove them to obtain PASS |
| Acquire ADC from an independently stable DC source | DAC electrically disconnected from ADC | A comparable first-conversion excursion would support an ADC/path hypothesis; independent source stability must be established |
| Record pre-start/post-first-event DAC holding/output, ADC data and DMA state with a trigger marker | Same electrical connection and stimulus | Tests indexing/event-order hypotheses; intrusive reads/markers may perturb timing and need their own controls |

Before timing variants, verify register semantics and timing bounds against the device reference manual/data sheet and the actual board. Proposed dwell values are candidates, not validated hardware instructions. Freeze a balanced variant order, at least ten power cycles per variant and a complete rollback/control sequence before acquisition. Do not treat successive samples as independent replicates.

## Connections and exact operator prompts

Before every physical change, display the specific instruction and obtain confirmation with power disconnected:

- For the existing-firmware baseline: disconnect ST-LINK CN1 USB; keep **D24/CN7-17 → D32/CN10-29**; remove both scope tip and ground; insulate the free tip; reconnect CN1 USB only after inspection.
- For optional analog observation: disconnect CN1 USB; retain the same loopback; connect scope ground to **CN10-27/GND**, tip to **D24/CN7-17**; use battery power without USB/charger and record actual settings; restore CN1 USB. Repeat a disconnected control around each observed block because the instrument changes the load.
- For an independent DC-input trial: stop before connecting anything. First select and document the actual external source, safe voltage/current bounds, ground path and protection. The later concrete instruction must remove D24→D32, connect the verified source output to **D32/CN10-29/PA0** and its return to **CN10-27/GND**, with power off. Do not join two driven outputs. Source/model/limits are presently unspecified, so this connection is not ready for execution.

The first two prompts specify known current access points. Any added marker pin, source connection or probe arrangement needs a separately verified pin map and exact instruction before use. Avoid external instrument USB/charging connections unless their ground paths become an explicitly planned factor.

## Evidence, acceptance and stopping rules

For phase I apply all unchanged 003 gates to every run, retaining FAIL even when the numerical oracle passes. Require recorded operator events, complete sequential records and independently verified FIR checks. A missing readiness frame, incomplete record or hardware counter error is an acquisition failure, not an outlier to delete.

For phase II freeze the new transport/timing/source contract before implementation. Require complete indexed first and warmup conversions, zero hardware/accounting errors, preserved raw samples and independently checked arithmetic. Define hypothesis comparisons in terms of first-sample residual, recurrence across power/reset trials, startup sample sequence and steady-window distribution; report observed ranges and every failure. Do not define a convenient first-sample rejection threshold after seeing the data. A mechanism claim requires a discriminating intervention plus corroborating register/analog evidence and controls for instrumentation loading. Otherwise report association and unresolved alternatives.

Retain raw UART, exact variant/build hashes, operator log, trigger/time records and instrument images with uncertainty and source provenance. This proposal does not establish absolute analog timing, calibrated voltage or a physical cause, and no phase is automatically scheduled or executed.
