# Board run at 216 MHz, 2026-12-23

[Русский](README_RU.md) · [Results and analysis](../../board_results.md) · [Board plan](../../hardware_plan.md)

Six captures of one session on NUCLEO-F767ZI, caches, prefetch and Flash accelerator off. The files are byte for byte those of the session. Nothing had to be redacted, because `raw.ndjson`, `session.json`, `summary.json` and `report.json` hold no ids of the hardware, names or paths.

## Files

| Path | Content |
| --- | --- |
| `exp001-01` to `exp001-03` | Unchanged Experiment 001 image: after programming, after RESET, after a supply interruption |
| `exp005-01` to `exp005-03` | Experiment 005 image, the same three starts |
| `*/raw.ndjson` | Every byte received from the UART. One line is one record; `timing` records hold the cycles of each measured call in order |
| `*/session.json` | Registration of the capture: random id, order, stated action, hashes of ELF and Flash dump, arrival of the frame. `started` and `begin` count seconds on the monotonic clock of the PC, `calendar_*` are Unix times |
| `*/summary.json` | Verdict and statistics of `analyze.py`; follows from `raw.ndjson` |
| `report.json` | Stage A and comparisons A2 to E of `baseline.py` |
| `flash_lines.ndjson` | Output of `flash_lines.py` for the board image; emulated counts, no measurement |
| `derived.json` | Relations found in the data, computed by `board_evidence.py` |
| `manifest.json` | Commits, hashes, flags, tools, registers, series, contracts and SHA-256 of every other data file |

In `timing` records, `data` is `q15_taps` (Q15 taps, the main comparison), `exp001` (float taps of Experiment 001, for C in Flash) or `exp001_ram` (the same in RAM). `empty` is a call without a filter.

## Repeat the evaluation

No board, programmer or ELF is needed. From the repository root, with Python 3.12 or later:

```sh
python -m pip install -r experiments/005_bit_exact_fir/requirements.txt
python experiments/005_bit_exact_fir/scripts/board_evidence.py
```

This compares the hashes of all data files, repeats stages A to E, computes `derived.json` and every row of the tables in both languages again, and ends with `board evidence: PASS`. CI runs it on Linux and Windows. The stages alone:

```sh
cd experiments/005_bit_exact_fir
python scripts/baseline.py results/target-216/exp001-0[123] --exp005 results/target-216/exp005-0[123] --output report-check.json
```

In PowerShell, write the six directories out, because it does not expand `[123]` for programs.

## Repeat the images

Build the commits named in `manifest.json` with the same compiler. The ELF hash depends on the build directory, because debug information holds paths. Compare the loaded bytes instead:

```sh
arm-none-eabi-objcopy -O binary exp005_fir.elf exp005_fir.bin
sha256sum exp005_fir.bin
```

The result has to equal `loadable_sha256`. `python scripts/flash_lines.py exp005_fir.elf` then gives `flash_lines.ndjson`.

## Not published

Flash dumps, `state.json` and `session.log` hold the contents of the board, the unique id of the microcontroller and the serial number of the ST-LINK. ELF and map files hold local paths. `flash_dump_sha256` in `session.json` names a dump that stays private; no check needs it.
