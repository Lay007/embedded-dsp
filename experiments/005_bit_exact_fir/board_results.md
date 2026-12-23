# Experiment 005: measurements on NUCLEO-F767ZI

[Русский](board_results_RU.md) · [Report](report.md) · [Status](status.md) · [Board plan](hardware_plan.md) · [Raw data](results/target-216/README.md)

Session of 2026-12-23, stages A to E, following the [board plan](hardware_plan.md). The original Experiment 003 image was restored afterwards.

## Result

- **Stage A: PASS**, three independent runs. All recorded medians and minima of Experiment 001 were reproduced to the cycle.
- **Stages A2 to E: PASS**, three independent runs. All Q15 outputs equal the reference of their rounding profile: 0 mismatches in the 40 cases.
- CMSIS-DSP Q15 is the fastest kernel: 134.5 cycles per sample at block 256, 3.0 % of a 48 kHz budget.
- The dual-MAC kernel that follows the contract is 2.4 to 2.7 times slower than CMSIS Q15 and 2.6 to 2.7 times faster than portable C Q15.
- In portable C, Q15 is 3 to 4 % **slower** than float32.
- The Flash accelerator, prefetch and the caches were off. The times follow the number of Flash lines that the code touches much better than the number of instructions. Whether this is the cause has not been tested. The ratios below hold for these images and this configuration, not for the kernels in general.

## What kind of statement is what

| Kind | Statements | How to check |
| --- | --- | --- |
| Measured directly | cycles of each call, all outputs, registers, frame counters, reset flags | `raw.ndjson` |
| Computed from it | median, percentiles, cycles per sample, block time, load, margin, ratios, spread | `scripts/board_evidence.py` computes every table row again |
| Relation found in the data | `641 + 132 N` for CMSIS Q15; share of prolonged calls against the SysTick period; period of four calls; 15 to 18 cycles per change of the Flash line | `derived.json`; valid only for the examined sizes and images |
| Engineering interpretation | SysTick causes most of the prolonged calls; taps in RAM save time because the Flash is not read for them | follows from known properties of the setup, no separate experiment |
| Hypothesis made **after** the measurement | the reading of code from Flash limits the kernels; the branch predictor causes the periods; one more UART character shifts the third run | not tested |
| Open | see [status](status.md#open-questions) | |

## Conditions

| Item | Value |
| --- | --- |
| Clock | nominal 216 MHz, 7 Flash wait states, accelerator, prefetch and caches off (`FLASH_ACR` = 7) |
| Experiment 001 image | `093bd555…e401c4`, equal to the recorded manifest |
| Experiment 005 image | `9418e84b26993bb195d6fe17b09a8f02f6049bca323bde2b394ed98d3dfca8d5`, commit `868c186`, GCC 15.3.1 20260627, `-O2` |
| Filter | 31 taps; CMSIS Q15 computes 32 with a zero tap |
| Calls | 8 for warm-up and 1,000 measured per series and run |
| Runs | after programming, after RESET, after a supply interruption stated as 10 s (the port was absent for 17.6 s) |
| Interrupts | SysTick every 1 ms, no DMA |
| Plausibility check | `ORDINARY` in all three runs |

The analyzer proved the new start before the second and third run of each stage from the frame counter or the reset flags, and the supply interruption from the power-on flag. Commits, hashes, flags, tools and registers are in the [manifest](results/target-216/manifest.json).

## Cycles

Series `q15_taps`. The median and cycles per sample are from the first run; minimum, p95, p99 and maximum are the extreme values of the three runs. The **maximum observed is not a worst-case execution time**: there were no other inputs, interrupts or DMA.

| Block | Kernel | Minimum | Median | p95 | p99 | Maximum observed | Cycles per sample |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | C float32 | 16,203 | 16,280 | 16,346 | 16,360 | 16,379 | 1,017.50 |
| 16 | CMSIS float32 | 3,516 | 3,516 | 3,516 | 3,595 | 3,618 | 219.75 |
| 16 | C Q15 | 16,889 | 16,889 | 16,955 | 16,968 | 16,972 | 1,055.56 |
| 16 | CMSIS Q15 | 2,753 | 2,753 | 2,753 | 2,831 | 2,863 | 172.06 |
| 16 | dual-MAC Q15 | 6,584 | 6,600 | 6,650 | 6,682 | 6,748 | 412.50 |
| 32 | C float32 | 31,702 | 31,779 | 31,848 | 31,859 | 31,877 | 993.09 |
| 32 | CMSIS float32 | 6,484 | 6,484 | 6,484 | 6,564 | 6,574 | 202.62 |
| 32 | C Q15 | 32,935 | 32,935 | 33,003 | 33,014 | 33,033 | 1,029.22 |
| 32 | CMSIS Q15 | 4,865 | 4,865 | 4,865 | 4,954 | 4,977 | 152.03 |
| 32 | dual-MAC Q15 | 12,408 | 12,424 | 12,475 | 12,543 | 12,565 | 388.25 |
| 64 | C float32 | 62,755 | 62,766 | 62,846 | 62,846 | 62,850 | 980.72 |
| 64 | CMSIS float32 | 12,396 | 12,396 | 12,466 | 12,477 | 12,479 | 193.69 |
| 64 | C Q15 | 64,984 | 64,984 | 65,063 | 65,065 | 65,079 | 1,015.38 |
| 64 | CMSIS Q15 | 9,089 | 9,089 | 9,089 | 9,178 | 9,214 | 142.02 |
| 64 | dual-MAC Q15 | 23,959 | 23,975 | 24,041 | 24,105 | 24,124 | 374.61 |
| 128 | C float32 | 124,633 | 124,775 | 124,781 | 124,796 | 124,805 | 974.80 |
| 128 | CMSIS float32 | 24,220 | 24,220 | 24,300 | 24,302 | 24,323 | 189.22 |
| 128 | C Q15 | 128,526 | 128,589 | 128,605 | 128,608 | 128,624 | 1,004.60 |
| 128 | CMSIS Q15 | 17,537 | 17,537 | 17,624 | 17,626 | 17,641 | 137.01 |
| 128 | dual-MAC Q15 | 46,990 | 47,006 | 47,121 | 47,137 | 47,152 | 367.23 |
| 256 | C float32 | 248,601 | 248,665 | 248,743 | 248,756 | 248,766 | 971.35 |
| 256 | CMSIS float32 | 47,868 | 47,868 | 47,949 | 47,950 | 47,971 | 186.98 |
| 256 | C Q15 | 257,027 | 257,044 | 257,119 | 257,125 | 257,143 | 1,004.08 |
| 256 | CMSIS Q15 | 34,433 | 34,433 | 34,522 | 34,541 | 34,558 | 134.50 |
| 256 | dual-MAC Q15 | 93,630 | 93,696 | 93,770 | 93,778 | 93,794 | 366.00 |

The interval contains the call and the barriers. An empty call takes 127 cycles, which are not subtracted.

## Load and speed

Block time and load use the median. The budget is 4,500 cycles per sample (216 MHz, 48 kHz) and assumes that the FIR is the only work. The margin uses the maximum observed. "vs" gives how many times fewer cycles are needed. The spreads are between the three runs.

| Block | Kernel | Block time, µs | Load, % | Margin, % | vs C float32 | vs C Q15 | Median spread, % | Maximum spread, cycles |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | C float32 | 75.37 | 22.61 | 77.25 | 1.00 | 1.04 | 0.0000 | 13 |
| 16 | CMSIS float32 | 16.28 | 4.88 | 94.97 | 4.63 | 4.80 | 0.0000 | 4 |
| 16 | C Q15 | 78.19 | 23.46 | 76.43 | 0.96 | 1.00 | 0.0000 | 2 |
| 16 | CMSIS Q15 | 12.75 | 3.82 | 96.02 | 5.91 | 6.13 | 0.0000 | 0 |
| 16 | dual-MAC Q15 | 30.56 | 9.17 | 90.63 | 2.47 | 2.56 | 0.0000 | 16 |
| 32 | C float32 | 147.12 | 22.07 | 77.86 | 1.00 | 1.04 | 0.0000 | 14 |
| 32 | CMSIS float32 | 30.02 | 4.50 | 95.43 | 4.90 | 5.08 | 0.0000 | 4 |
| 32 | C Q15 | 152.48 | 22.87 | 77.06 | 0.96 | 1.00 | 0.0000 | 15 |
| 32 | CMSIS Q15 | 22.52 | 3.38 | 96.54 | 6.53 | 6.77 | 0.0000 | 2 |
| 32 | dual-MAC Q15 | 57.52 | 8.63 | 91.27 | 2.56 | 2.65 | 0.0000 | 9 |
| 64 | C float32 | 290.58 | 21.79 | 78.18 | 1.00 | 1.04 | 0.0000 | 0 |
| 64 | CMSIS float32 | 57.39 | 4.30 | 95.67 | 5.06 | 5.24 | 0.0000 | 1 |
| 64 | C Q15 | 300.85 | 22.56 | 77.40 | 0.97 | 1.00 | 0.0000 | 13 |
| 64 | CMSIS Q15 | 42.08 | 3.16 | 96.80 | 6.91 | 7.15 | 0.0000 | 15 |
| 64 | dual-MAC Q15 | 111.00 | 8.32 | 91.62 | 2.62 | 2.71 | 0.0000 | 13 |
| 128 | C float32 | 577.66 | 21.66 | 78.33 | 1.00 | 1.03 | 0.0004 | 9 |
| 128 | CMSIS float32 | 112.13 | 4.20 | 95.78 | 5.15 | 5.31 | 0.0000 | 20 |
| 128 | C Q15 | 595.32 | 22.32 | 77.67 | 0.97 | 1.00 | 0.0000 | 14 |
| 128 | CMSIS Q15 | 81.19 | 3.04 | 96.94 | 7.11 | 7.33 | 0.0000 | 1 |
| 128 | dual-MAC Q15 | 217.62 | 8.16 | 91.81 | 2.65 | 2.74 | 0.0000 | 0 |
| 256 | C float32 | 1,151.23 | 21.59 | 78.41 | 1.00 | 1.03 | 0.0000 | 0 |
| 256 | CMSIS float32 | 221.61 | 4.16 | 95.84 | 5.19 | 5.37 | 0.0000 | 5 |
| 256 | C Q15 | 1,190.02 | 22.31 | 77.68 | 0.97 | 1.00 | 0.0000 | 0 |
| 256 | CMSIS Q15 | 159.41 | 2.99 | 97.00 | 7.22 | 7.47 | 0.0000 | 0 |
| 256 | dual-MAC Q15 | 433.78 | 8.13 | 91.86 | 2.65 | 2.74 | 0.0000 | 1 |

## Between the runs

| Comparison | Median | Minimum |
| --- | --- | --- |
| Stage A, three runs against the record of Experiment 001 | 0.0 % | 0.0 % |
| Experiment 005, three runs with each other, all 42 series | up to 0.0081 % | up to 2 cycles |

**Independent means here: a new start of the board between the runs is proven. It does not mean three random samples.** This small spread is therefore weaker evidence than it looks. The first two frames of each image are **equal byte for byte**: after a RESET without a supply interruption, the program repeats exactly. The third run differs in 9,135 of 42,000 calls. Its `begin` record is one character longer, because `reset_flags` has nine digits instead of eight. One UART character lasts 87 µs, which shifts everything after it against SysTick. That explanation fits but was not tested. Either way, the three runs hold only two different sequences of times. More RESETs would not add any; a deliberate shift would.

## One factor at a time

| Stage | Compared | Change of the median | Reading |
| --- | --- | --- | --- |
| A2 | same `float32` kernels, other image | C −2.8 to −3.0 %, CMSIS −1.2 to −2.1 % | the instructions of the kernels are equal; address and measuring code differ. The empty call became 11 cycles longer, so the measuring overhead does not explain the gain |
| A3 | C float32, taps in RAM instead of Flash | −8.4 to −8.7 % | 93 cycles per sample less at all three sizes, 3.0 per tap. Measured for this kernel and this image only |
| B | other taps and input | C +0.05 to +0.40 %, CMSIS 0.00 % | the values hardly matter |
| C | C Q15 against C float32 | +3.1 to +3.7 % | the smaller format gives no speed in portable C |
| D | CMSIS Q15 against C Q15 | −83.7 to −86.6 % | library kernel, 6.1 to 7.5 times faster |
| E | dual-MAC against C Q15 | −60.9 to −63.5 % | 2.56 to 2.74 times faster |

Stage D also changes the rounding rule and the number of taps. CMSIS Q15 against CMSIS float32, both from the library, is 1.28 to 1.39 times faster.

**Block size.** The minimum of CMSIS Q15 equals `641 + 132 N` cycles at the five measured sizes, 16, 32, 64, 128 and 256. This is an empirical relation for this image. It says nothing about other sizes: `arm_fir_q15` handles four samples at a time and a remainder in separate code, which was not measured. The fixed part is 23 % at block 16 and 2 % at block 256. For portable C, going from 16 to 256 samples saves only 5 %. A larger block saves cycles but delays the output: the input of 256 samples alone takes 5.3 ms at 48 kHz.

**SysTick.** For both CMSIS kernels and C Q15 up to block 128, the share of calls prolonged by more than 40 cycles is within 0.6 percentage points of the call duration divided by the 216,000 cycles between two SysTick interrupts. Such a call is 50 to 125 cycles longer. The agreement supports SysTick as the reason; the interrupt itself was not recorded. The rule does not fit the dual-MAC and C float32 kernels, whose times also vary for another reason, see below. At block 256 portable C runs longer than 1 ms, so every call contains at least one and the minimum is not free of interrupts either.

## Why the kernels differ so much

**Hypothesis, not a result.** This analysis was made **after** the measurement and was not in the plan. `scripts/flash_lines.py` counts in the emulator how often a call moves to another 32-byte line of the Flash. Block 256:

| Kernel | Instructions per sample | Line changes per sample | Cycles per instruction | Cycles per line change |
| --- | ---: | ---: | ---: | ---: |
| C float32 | 195.9 | 62.5 | 4.96 | 15.6 |
| CMSIS float32 | 86.7 | 11.5 | 2.16 | 16.3 |
| C Q15 | 180.3 | 66.3 | 5.57 | 15.1 |
| CMSIS Q15 | 59.9 | 7.9 | 2.24 | 17.1 |
| dual-MAC Q15 | 122.4 | 20.8 | 2.99 | 17.6 |

Over all 34 series with a filter, cycles per line change stay between 15.1 and 18.2, while cycles per instruction go from 2.2 to 5.6. A fit with the line changes of code and data misses no series by more than 9.2 %; a fit with the number of instructions misses by up to 50 %. If one kernel is left out of the fit and then predicted from the others, the line model misses by 6 to 11 % for four kernels and by 34 % for C float32. The reason for the last value: only that kernel reads taps from Flash, so without it the factor for data lines is not determined.

The machine code shows where the lines come from:

- The inner loop of C Q15 has only 16 bytes, but it lies across a line boundary. Each product costs two line changes.
- The inner loop of the dual-MAC kernel has 32 bytes, also across a boundary: two changes for four products.
- CMSIS Q15 computes four outputs at once: 16 products in a loop of 76 bytes on three lines.

If the hypothesis is right, the library kernel gains mainly by the number of products per line of code, and not by `SMLALD` alone. The data do not prove this. No address was changed on purpose, the 34 series contain only five kernels, and the number of lines goes together with loop length, unrolling and branches. The emulator counts the path of the code and not the reads on the bus. "Cycles per change" is a quotient and not the time of one Flash read.

The hypothesis gives a prediction that a controlled experiment can refute: the same loop of C Q15 inside a single line should be much faster. With the accelerator or the caches on, all ratios can change.

## Unexpected observations

| Observation | State |
| --- | --- |
| Dual-MAC is far behind CMSIS Q15, although both use dual multiplications | Hypothesis 5 rejected for this configuration; the reason is open |
| C Q15 is slower than C float32 | Measured; the reason is open |
| Runs after programming and after RESET are equal byte for byte | Consistent with a start that is locked to one clock |
| Dual-MAC times repeat with a period of four calls: at block 64 it is 23,959, 23,959, 24,026, 23,975 | Not an interrupt. Input, state and output repeat from call to call, so something kept in the core differs. The additions are the same at all five sizes, 0, 0, 66 or 67, and 16 cycles, so they belong to the call and not to the samples. The most frequent value at each position is the same in all three runs. The branch predictor is a candidate, **not verified** |
| C float32 in the `exp001` series repeats with a period of three calls, +30 and +65 cycles at all three sizes | same |
| In all five `q15_taps` series of C float32, the first measured call is the fastest, by 11 to 77 cycles | Unexplained. Their minimum is a single call, so the median has to be used here |

## The procedure on real hardware

The programmer, ST-LINK and port behaved as `board_session.ps1` expects: identification, two equal dumps, three writes with verification, `MCU Reset` after each. No step stopped. The restored Flash has the same hash as the backup, and the Experiment 003 image sent `ready` after RESET.

## Deviations from the plan

One addition was made during the session. The first frame after programming has the number 0, so a later RESET is proven only by another frame 0. It begins 3 s after the button, too soon for a command typed by hand. A small program therefore waited for the event and then started the normal `capture` step:

- before the second captures it read the UART, sent nothing and reacted when the frame broke off;
- before the third captures it watched the list of serial ports until the ST-LINK port had disappeared and returned.

All four of these captures used it. The published version is [capture_on_event.py](scripts/capture_on_event.py). It joins the two programs of the session and adds options and tests; in this form it has **not** run on the board.

**Influence on the evidence.** The program chooses only the moment when a capture begins. The bytes, the verdict and the proof of the start come from the unchanged `board_session.ps1` and `session.py`:

- If the board had not been reset, its frame counter would have gone on, and the capture would not have counted as independent.
- Opening the port did not start the board. The firmware waits 3 s before its first frame, but in all six captures that frame began 1.1 to 2.3 s after the port was opened. The board had started before.
- The program itself passed on the action `reset` or `power-cycle`. That entry stays a statement, as before; the power-on flag confirms the supply interruptions.

Between captures the UART was also read twice for about a minute, to learn how long a running board stays silent. All other steps followed the plan.

## What was not measured

- worst-case time, or behavior with DMA and other interrupts;
- enabled caches, accelerator or prefetch, code in RAM, other compilers and optimization levels;
- the influence of code placement on purpose;
- another board, temperature or supply; the absolute clock frequency; power;
- execution inside the kernel: on the board only the outputs and the duration are checked.

## Data

The raw logs of all six captures, the comparison and the manifest are in [results/target-216](results/target-216/README.md), byte for byte as recorded. Flash dumps, ids of the hardware and the ELF files are not published. `python scripts/board_evidence.py` repeats the evaluation without a board.
