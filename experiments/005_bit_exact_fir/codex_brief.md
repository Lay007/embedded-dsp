# Review task: board results of Experiment 005

[Русский](codex_brief_RU.md) · [Results](board_results.md) · [Data](results/target-216/README.md) · [Status](status.md)

Task: check the **measured data and the conclusions** of the board session of 2026-12-23. Do not audit the whole infrastructure again and do not touch hardware. The reports, tables and tests of the author are no evidence. Start the answer with PASS, FIX or NEEDS_EVIDENCE, then list confirmed defects with file, line and a reproducing input.

## Revisions

| What | Value |
| --- | --- |
| Previously reviewed | `6512e7dcbeae2502469516c245569ff15fa1adcb` |
| To be reviewed | `c6b54d624f1cb660b78fc3ee2d82a13b6f7c305e` |
| Compare | [previous...new](https://github.com/Lay007/embedded-dsp/compare/6512e7dcbeae2502469516c245569ff15fa1adcb...c6b54d624f1cb660b78fc3ee2d82a13b6f7c305e) |
| Experiment 005 image on the board: commit recorded by `check` | `868c1867df2a2dbb9700aeb03a41bd1b693c7134` |
| Last commit that changed its firmware sources | `5bd3820fd428f85686d28e2d76b1c6d14996cfc1`; both commits give the same loaded bytes |
| Experiment 001 image on the board | `748bd96cd69d37622139a6d2bb82966e3e1d18cd` |
| Later commits | documentation, evidence and tools, not the firmware |

Hashes of the ELF files and of the loaded bytes are in the [manifest](results/target-216/manifest.json).

## Data

[results/target-216](https://github.com/Lay007/embedded-dsp/tree/c6b54d624f1cb660b78fc3ee2d82a13b6f7c305e/experiments/005_bit_exact_fir/results/target-216): `exp001-01` to `-03` and `exp005-01` to `-03`, each with `raw.ndjson`, `session.json` and `summary.json`; `report.json`, `flash_lines.ndjson`, `derived.json`, `manifest.json`. The [guide](results/target-216/README.md) explains every file.

A `raw.ndjson` is one frame, one JSON record per line, from `begin` to `end`. In Experiment 005 a series is a record with `"type":"timing"`: `data`, `implementation`, `block`, `warmup` and `cycles` with 1,000 durations in the order of the calls. Series: `q15_taps` with 6 implementations and 5 blocks, `exp001` with 3 and 3, `exp001_ram` with 1 and 3, together 42. Experiment 001 has no `data` field and 101 durations.

## Main task: independent statistics

Compute everything from `raw.ndjson` with **your own code**. Do not read `summary.json`, `report.json` or `derived.json`, and do not import `analyze.py`, `session.py`, `baseline.py` or `board_evidence.py`. Only then compare with the published numbers.

1. Minimum, median, p95, p99 and maximum of every series and run. The percentiles are the 950th and 990th of 1,000 sorted values.
2. Both [tables](board_results.md#cycles): which value comes from the first run and which from all three; cycles per sample, time at 216 MHz, load and margin at 48 kHz (4,500 cycles per sample), ratios, spreads.
3. Stage A: median and minimum of the six filter series against `experiments/001_fir/results/target-216/uart.ndjson`.
4. Stages A2 to E, in percent.

## Questions

1. **Independence.** Do frame counter and reset flags prove a new start before runs 2 and 3? Runs 1 and 2 are equal byte for byte. Is it stated clearly enough that they are no two random samples?
2. **Program that started four captures.** `scripts/capture_on_event.py` and the [deviations](board_results.md#deviations-from-the-plan). Is there a sequence of events in which it makes a false proof of a start possible? Does the time from opening the port to the first frame support that the port did not start the board?
3. **`641 + 132 N`.** Is it stated only as an empirical relation at five sizes?
4. **SysTick.** Does the share of calls longer than the minimum by more than 40 cycles support the interpretation? Is the limit of 40 cycles arbitrary, and does the result depend on it?
5. **Flash lines.** Is the model with two factors and a constant for 34 series of only five kernels overfitted? What do the predictions for a kernel left out show? Is there a competing explanation with equal or better agreement, for example loop iterations or taken branches? Is a causal claim left anywhere?
6. **Period of the dual-MAC kernel.** Does the pattern of four calls exist in all three runs and at all sizes? Does the code between the timed calls offer an explanation other than the branch predictor?
7. **Taps in RAM.** Is the statement limited to the measured kernel and image?
8. **One more UART character** as the reason for the differences of the third run: consistent, or refuted by the data?
9. **Observed maximum.** Is it presented as a WCET anywhere?
10. **D18, `868c1867df2a2dbb9700aeb03a41bd1b693c7134`.** The pattern `$errorLine` in `board_session.ps1`: a missed failure, or a harmless line that stops a step.
11. **Published data.** Anything private, or anything missing that is needed for a repetition?

## Commands of the author

For comparison after your own computation. Linux or WSL, Python 3.12 or later:

```sh
git clone -b feat/exp005-bit-exact-fir https://github.com/Lay007/embedded-dsp && cd embedded-dsp
git checkout c6b54d624f1cb660b78fc3ee2d82a13b6f7c305e
E=experiments/005_bit_exact_fir
python3 -m pip install -r $E/requirements.txt
python3 $E/scripts/board_evidence.py
python3 $E/scripts/baseline.py $E/results/target-216/exp001-0[123] --exp005 $E/results/target-216/exp005-0[123]
(cd $E/scripts && python3 -m unittest -v test_board_evidence)
```

Images: build the commits above with `arm-none-eabi-gcc` 15.3.1 as in the [guide](README.md), then compare `objcopy -O binary` with `loadable_sha256`. Another compiler version gives other bytes.

## Known limits

- One session, one board, one placement of the code, caches and accelerator off.
- On the board only outputs and durations are checked. The execution inside the kernels was traced in the emulator only.
- Which button was pressed is a statement of the operator. The power-on flag confirms the supply interruptions.
- The published `capture_on_event.py` joins two programs of the session and has not run on the board in this form.
- Flash dumps and ids of the hardware are private. No check needs them.
