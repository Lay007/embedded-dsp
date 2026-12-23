# Experiment 005 board measurement plan

[Русский](hardware_plan_RU.md) · [Guide](README.md) · [Report](report.md) · [Status](status.md)

**Executed on 2026-12-23**, stages A to E, see the [board results](board_results.md). The text below is the plan as it was used; one [addition](board_results.md#deviations-from-the-plan) concerns the moment of the captures. Every further step that touches the board needs approval; the [status](status.md#next-step) records what is approved. The board should hold the image used by Experiments 003 and 004, see the [state of the lab board](../../platforms/stm32f767zi/README.md#state-of-the-lab-board).

## Is Experiment 005 comparable with Experiment 001?

Checked against both sources and the disassembly of both 216 MHz images built with GNU Arm 15.3.1. The Flash accelerator and prefetch are off in both (`FLASH_ACR` = 7), so no earlier contents of a cache or the accelerator can influence a call. Only the 32-byte Flash read line and the branch predictor carry over.

| Property | Experiment 001 | Experiment 005 | Effect |
| --- | --- | --- | --- |
| Core clock, Flash latency, caches | 216 MHz, 7 wait states, off | same | none expected |
| Optimization flags | `-O2 -ffp-contract=off -fno-fast-math -fno-lto`, `ARM_MATH_LOOPUNROLL` | same | none expected |
| Float kernel instructions | `fir_f32_process`, `arm_fir_f32` | identical | none expected |
| Kernel address modulo 32 | C 0, CMSIS 20 | C 8, CMSIS 28; Q15: C 24, dual 24, CMSIS 4 | possible, Flash is read in 32-byte lines; changes with every relink |
| Instructions between DWT reads | call through a pointer, `DSB`, `ISB` | same calls, one load less | a few cycles; the empty call shows it |
| Warm-up and repetitions | 8 and 101 | 8 and 1000 | compare the first 101 as well |
| Blocks | 16, 64, 128 | 16, 32, 64, 128, 256 | use the common three |
| Taps of the C float kernel | read from Flash | RAM; `exp001` series uses Flash | measured by `exp001_ram` |
| Taps of the CMSIS float kernel | RAM, reversed | same | none expected |
| Tap values | original binary32 | quantized to Q1.15; `exp001` series uses the original | data-dependent timing is unlikely but not excluded |
| Input | noise | low-pass case; `exp001` series uses the noise | as above |
| Buffers | static, DTCM | static, DTCM, larger state | none expected |
| Work between timed calls | XOR of samples | buffer inversion, FNV-1a over all bytes | outside the interval; may change the state of the branch predictor and shifts the calls relative to SysTick |
| Interrupts | SysTick every 1 ms | same, no other source enabled | see below |

The earlier claim that the harness simply matches Experiment 001 was too strong: the taps of the C float kernel were in different memories.

## Stages

Each comparison should change one factor. The last column names everything that changes, including what cannot be separated.

| Stage | Firmware and series | Compared with | Isolates |
| --- | --- | --- | --- |
| A | Original Experiment 001 image, float32 | its recorded results | board, supply and session repeatability; the machine code is identical |
| A2 | Experiment 005, `exp001`, float32 | A | image layout **and** measurement code, not separable |
| A3 | Experiment 005, `exp001_ram`, C float32 | A2 | tap placement: Flash or RAM |
| B | Experiment 005, `q15_taps`, float32 | A3 for C, A2 for CMSIS | coefficient **and** input values, not separable |
| C | `c_q15` | B, `c_f32` | number format with portable C; another code address |
| D | `cmsis_q15`, 31 taps padded to 32 | C and E | library kernel, floor instead of ties away, 32 instead of 31 taps, another code address |
| E | `dual_q15` | C | two MACs per instruction, same rounding, taps and data; another code address |

D and E differ in algorithm, tap count **and** rounding contract. Their cycle ratio is not the price of rounding alone. The code address is uncontrolled in every comparison except A. If B differs from its reference by more than the spread within a series, coefficients and input need separate series before the difference is explained. The block size is a factor inside each stage. A cache build is a separate series and is never compared with A.

## Acceptance of stage A

The recorded medians for 16, 64 and 128 samples are 18,205, 70,739 and 140,840 cycles for C and 3,559, 12,641 and 24,745 for CMSIS. `scripts/baseline.py` reads every raw log again. It compares the median **and** the minimum of each filter series in every complete frame with the record and takes the largest deviation:

| Largest deviation | Result | Consequence |
| --- | --- | --- |
| up to 0.1 % | `PASS` | normal repeatability, continue with A2 |
| above 0.1 %, up to 1 % | `PASS`, listed as "needs an explanation" | explain it in the report before using B to E |
| above 1 %, up to 3 % | `REPEAT` | restore the board, find the cause, then repeat stage A in a new session with another `-Work` directory. More captures in the same session do not help: the largest deviation stays in the evaluation |
| above 3 % | `STOP` | B to E are not compared with Experiment 001 |

`PASS` also needs at least three independent runs with a reset between them, at least one of them after a power cycle. Without that the result is `INCOMPLETE`.

**Where the limits come from.** The image is identical, caches are off, and core, SysTick and UART clocks come from one PLL. The one known source of variation is the position of the SysTick interrupt relative to the calls. It can move a median between a call without and with an interrupt. In the record this is at most 0.08 % (C at 128 samples, 140,747 to 140,856 cycles) and it does not move a minimum. So 0.1 % lies just above the explained variation. The limits of 1 and 3 % are a convention: small against the differences expected in stages C to E, but not derived from measured spread, because there is no second session yet. If stage A shows a larger natural spread, change the limits in a separate commit before looking at B to E, not after.

### What counts as an independent run

Three files are not three runs. Each capture is registered by `scripts/session.py` in its own directory:

| File | Content |
| --- | --- |
| `raw.ndjson` | every received byte |
| `session.json` | random capture id, series and number of the capture, times of the PC from the monotonic clock and the calendar, arrival time and size of the frame, hash of the image and of the Flash read back after programming, stated operator action |
| `summary.json` | verdict; accepted only if a new analysis of the raw log gives the same content |

Only data that the board sends can prove that it started again. Clocks of the PC never do:

| Level | Statement | Method |
| --- | --- | --- |
| verified | The board started again between two captures | The frame counter did not advance, or `reset_flags` differ. The firmware reads and clears these flags once after each start |
| verified | Power cycle | Flag `PORRSTF` in `reset_flags` of the capture after it, and a proven start. Without the flag the capture does not count as a power cycle |
| inferred | A reset is likely, or the board probably ran on | Frames counted by the board against the monotonic clock. This never adds an independent run |
| stated by the operator | Which action was performed | Reported as a statement |

Captures without a proven start in between count as one run. If the board sent frame 0 before a reset and frame 5 after it, nothing distinguishes this from a board that ran on; reset it again and start the capture at once. `capture` prints the relation to the previous capture immediately. A counter that is higher than the elapsed time allows is a contradiction and blocks the verdict. If the calendar and the monotonic clock disagree, for example after a time correction, the times support no conclusion at all; proofs from the board stay valid.

| Also checked | Method |
| --- | --- |
| Image | Flash read back holds every byte of the ELF; for Experiment 001 also all outputs, registers and the compiler name equal the record |
| Same capture given twice, or copied | Same id, the same number in the series, or overlapping times |
| Frame sent by a real line | It cannot arrive faster than 115,200 baud allow |

Equal frames are **not** a reason for refusal. SysTick and UART start from the same clock after the PLL has locked, so the first frame after a reset may repeat byte for byte. Which button was pressed, that the supply was really off, and that nobody edited the files remain statements of the operator. A deliberate forgery is not detected.

What the existing record shows, and what it does not:

- **Spread within a series.** Every long call contains a SysTick interrupt, which adds about 60 to 110 cycles. The share of such calls is 9 %, 33 to 34 % and 65 % for C at 16, 64 and 128 samples. The ratio of call length to the 216,000 cycles between two interrupts predicts 8, 33 and 65 %. The spread from minimum to maximum is up to 2.5 % for CMSIS at 16 samples and below 0.8 % in the other filter series.
- **The median is not always free of interrupts.** For C at 128 samples it contains one, 140,840 against a minimum of 140,747 cycles. Extrapolated to 256 samples, C needs about 281,000 cycles, so every call will contain at least one. Compare minimum and median.
- **Repeatability between sessions is unknown.** Both frames come from one run of one flashed image. There is no second session, no power cycle and no second board. Stage A is the first measurement of it.
- **Warm-up.** Eight calls settle the filter history after at most two. With caches off, the first recorded call does not stand out.
- **Coefficient placement** is measured by A3. **Code placement** is not controlled; a separate image with shifted kernels would be needed.

## Metrics

| Metric | Source |
| --- | --- |
| Cycles per block and per sample; min, median, p95, p99, maximum observed | `timings` in `summary.json` |
| Median of the first 101 calls | same, for comparison with Experiment 001 |
| Minimum duration of a call | same; see [plausibility](#plausibility-of-the-durations) |
| Budget and margin at 48 kHz | same; margin uses the maximum observed |
| Saturated outputs in the timed series | same; recomputed on the PC |
| Numerical error | output hashes and float words of the check phase |
| RAM and Flash | linker map, `arm-none-eabi-size` |

| Block | 16 | 32 | 64 | 128 | 256 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Budget at 216 MHz and 48 kHz, cycles | 72,000 | 144,000 | 288,000 | 576,000 | 1,152,000 |

The budget is `216 MHz / 48 kHz = 4500` cycles per sample. It assumes that the FIR is the only load. The maximum observed is **not** a worst-case execution time: other inputs, interrupts and DMA were not present.

Images built with GNU Arm 15.3.1 use 122,372 bytes of Flash and 18,192 bytes of RAM at 216 MHz. This includes all kernels, vectors and test code, so it is not the cost of one filter.

## Plausibility of the durations

| Class | Condition | Effect |
| --- | --- | --- |
| Impossible | Shorter than the multiplications allow, or not longer than the empty call | `FAIL` |
| Suspicious | Shorter than half a cycle per instruction of the examined builds; no SysTick visible where at least five are expected; a larger block not slower; two kernels with the same median | `PASS` with a `SUSPICIOUS` line and an entry in `plausibility` |
| Unusual | Everything else, for example a slow outlier | reported in the statistics |

The Cortex-M7 has one integer MAC pipeline with a throughput of one MAC per cycle ([Arm DDI 0489F](https://developer.arm.com/documentation/ddi0489/f/), 1.2.1). A Q15 kernel with one product per instruction therefore needs at least 31 cycles per sample, and one with `SMLALD` at least 16. For floating point the documentation gives only dual issue as a general limit, so the bound there is 31/2. These are bounds for impossible times. Real calls take several times longer, because the kernels execute between 58 and 195 instructions per sample.

## Images

| Image | SHA-256 of the ELF | Checked |
| --- | --- | --- |
| Experiment 001, 216 MHz | `093bd555dd25435124edc791f39aa7b39feec0d7fea83efee59d544393e401c4` | local file equals the committed manifest |
| Experiment 003, used by 004, restore image | `d849b656f3a887c4e16657be21e973b83c9126e7674a15e6af63c4a8f3a7fda8` | local file equals the committed manifest |
| Experiment 005, 216 MHz | record at build time | `check` brings it up to date with the clean, pushed commit |

The ELF contains debug paths, so its hash depends on the build directory. Record commit, compiler version and hash together.

## Procedure

`scripts/board_session.ps1` performs one step per call from the repository root in PowerShell. PowerShell does not stop when an external program fails, so the script checks the exit code, the programmer output, the files and their hashes after every command. Any line that starts with the word `Error`, with or without a colon, or that reports a failed reset counts as a failure in either output stream, whatever the exit code. Lines that only name a property, such as `Error correction` or `Error code: 0`, do not. A program that runs longer than `-MaximumSeconds` (900) is stopped with its child processes. The script stops at the first problem and a step that did not finish is not recorded as done. Steps that touch the board refuse to run without `-Approved`. All files go to `exp005-session` in the user profile, outside the repository.

`scripts/test_board_session.py` runs the script with a simulated programmer, Flash and serial port: the complete session, failures of each step and the order of the steps. **Not checked:** the behavior of the real programmer, ST-LINK, serial port and board.

**One session, one board.** `backup` accepts exactly one connected ST-LINK and records its serial number and the identity of the microcontroller: `CPUID`, `DBGMCU_IDCODE`, the 96-bit unique id and the Flash size register (RM0410 Rev 5, 44.6.1, 45.1 and 45.2). Every later access names this ST-LINK with `sn=` (UM2237). The identity is read again before anything is written and once more afterwards. A backup is never written to another microcontroller. Two limits remain. The identity check and the write are separate programmer calls, so a target exchanged behind the same ST-LINK within these seconds is noticed only after the write. And `capture` cannot check the identity, because connecting with SWD resets the board. Do not exchange anything during the session.

```powershell
$session = 'experiments/005_bit_exact_fir/scripts/board_session.ps1'
```

1. Obtain approval for this session. Confirm that no Experiment 004 run is active. Record the connected modules and jumpers. Configure the Experiment 005 image as described in the [guide](README.md#firmware-and-emulation).
2. Check tools, free space, commit, image hashes and the kernel trace of the board image. The step first runs `cmake --build`, so that an image left from an earlier commit is not used. Nothing touches the board.

   ```powershell
   & $session check
   ```

   The step needs the Python packages of `requirements.txt`. If the default interpreter lacks them, create an environment in the ignored build directory once and pass it to **every** call with `-Python`:

   ```powershell
   python -m venv experiments/005_bit_exact_fir/build/venv
   $python = "$PWD/experiments/005_bit_exact_fir/build/venv/Scripts/python.exe"
   & $python -m pip install -r experiments/005_bit_exact_fir/requirements.txt
   & $session check -Python $python
   ```

3. Connect only the board of this experiment; a second ST-LINK stops the step. Read its identity and the complete Flash twice. This writes nothing but resets the board. The step stops unless both reads are equal and hold the Experiment 003 image. If the board holds something else, clarify that first; the two dumps remain.

   ```powershell
   & $session backup -Approved
   ```

4. Stage A. Program the Experiment 001 image. The step reads the Flash back and compares it. Capture, press RESET, capture, disconnect the supply for ten seconds, capture. Start each capture directly after the action. If it prints `nothing proves a reset`, press RESET and repeat the capture; for the third one repeat the power cycle. The port number can change after a power cycle.

   ```powershell
   & $session program -Image exp001 -Approved
   & $session capture -Image exp001 -Action program -Port COMx -Approved
   & $session capture -Image exp001 -Action reset -Port COMx -Approved
   & $session capture -Image exp001 -Action power-cycle -Port COMx -Approved
   ```

5. Judge the baseline. Continue only with `stage A: PASS`. The next step repeats this judgment and refuses to program Experiment 005 otherwise.

   ```powershell
   & $session judge
   ```

6. Program Experiment 005 and capture three runs with the same actions. A frame takes about 50 seconds, and a capture may have to wait for the next one.

   ```powershell
   & $session program -Image exp005 -Approved
   & $session capture -Image exp005 -Action program -Port COMx -Approved
   & $session capture -Image exp005 -Action reset -Port COMx -Approved
   & $session capture -Image exp005 -Action power-cycle -Port COMx -Approved
   ```

7. Judge both stages. `A2 to E: PASS` means only that the runs of Experiment 005 agree with each other within the limits of stage A and that enough independent runs exist. The comparisons themselves have no limits; they are results. Look at A2 before B to E. `report.json` holds all comparisons.

   ```powershell
   & $session judge
   ```

8. Restore the Flash from the backup. The step checks the board, writes, reads the Flash again and compares the hashes. If one of the two copies was damaged, it uses the other. If something else changed the Flash since the last step, its contents are kept as `before-restore-*.bin` first. Then start `ready` and press RESET: the restored image must send its start record. Do not use a power cycle here. The image sends the record once, and the port appears too late to receive it. Press RESET a few seconds after the prompt, when the port is open. If no record arrives within 60 seconds, repeat `ready`; this alone does not mean that the restore failed.

   ```powershell
   & $session restore -Approved
   & $session ready -Port COMx -Approved
   ```

9. Archive the session directory. Copy raw logs, `session.json`, summaries and `report.json` into `results/` only after a separate review. Flash dumps, `state.json` and `session.log` identify the hardware and stay outside the repository.

**If something fails.** `STOP`, `FAIL`, an interrupted write or a full disk end the measurements. The script names the image that the board holds; after an interrupted write this is `unknown`, and only `restore` is accepted as the next write. Step 8 is available at any time after the backup. An interrupted capture is stored as `INCOMPLETE`, named and left out by `judge`; repeat it. A capture with `FAIL` stays in the evaluation and blocks it. If the backup is unusable, program the Experiment 003 image from the table above by hand, after a new approval. The command form is in [Experiment 000](../000_bringup/README.md); use the ELF of Experiment 003 and name the ST-LINK with `sn=`.

A cache build is not part of this session. It needs its own directory and must not be passed to `baseline.py`, which refuses it.

### Checklist at the board

| | Before | |
| --- | --- | --- |
| ☐ | No Experiment 004 run is active, approval is given for writing the Flash | |
| ☐ | `check` reports `done`; note commit and image hash | |
| ☐ | Jumpers and modules are written down | |
| ☐ | No other ST-LINK is connected; nothing will be exchanged until `restore` | |

| | At the board | Expected |
| --- | --- | --- |
| ☐ | `backup` | two equal dumps, Experiment 003 recognized |
| ☐ | `program -Image exp001`, capture | `PASS, 1 frame` |
| ☐ | RESET, capture | `PASS, 1 frame`, `the board started again` |
| ☐ | supply off for 10 s, capture | `PASS, 1 frame`, `the board started again` |
| ☐ | `judge` | `stage A: PASS`; otherwise go to `restore` |
| ☐ | `program -Image exp005`, the same three captures | as above |
| ☐ | `judge` | `A2 to E: PASS`, note `SUSPICIOUS` lines |
| ☐ | `restore`, `ready` with RESET | equal hashes, `Experiment 003 is ready` |

## What this session cannot show

- worst-case execution time, or behavior with interrupts and DMA;
- speed at other optimization levels, compilers or memory layouts;
- energy per sample;
- a fair comparison with an FPGA, which needs transfer overhead and its own board run.
