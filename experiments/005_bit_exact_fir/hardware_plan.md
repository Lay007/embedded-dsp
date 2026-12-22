# Experiment 005 board measurement plan

[Русский](hardware_plan_RU.md) · [Guide](README.md) · [Report](report.md) · [Status](status.md)

**Not executed.** Every step that touches the board needs separate approval. The board currently holds the image used by Experiments 003 and 004.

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
| C | `c_q15` | B, `c_f32` | number format with portable C |
| D | `cmsis_q15`, 31 taps padded to 32 | C and E | library kernel, floor instead of ties away, 32 instead of 31 taps, another code address |
| E | `dual_q15` | C | two MACs per instruction, same rounding, taps and data; another code address |

D and E differ in algorithm, tap count **and** rounding contract. Their cycle ratio is not the price of rounding alone. The code address is uncontrolled in every comparison except A. If B differs from its reference by more than the spread within a series, coefficients and input need separate series before the difference is explained. The block size is a factor inside each stage. A cache build is a separate series and is never compared with A.

## Acceptance of stage A

The recorded medians for 16, 64 and 128 samples are 18,205, 70,739 and 140,840 cycles for C and 3,559, 12,641 and 24,745 for CMSIS. `scripts/baseline.py` applies these limits to the largest deviation of any median in any run:

| Largest deviation | Result | Consequence |
| --- | --- | --- |
| up to 1 % | `PASS` with at least three runs | continue with A2 |
| above 1 %, up to 3 % | `REPEAT` | find the cause, then capture again |
| above 3 % | `STOP` | B to E are not compared with Experiment 001 |

The three runs need a reset between them, one of them a power cycle. The limits are a preliminary convention, not a statistical guarantee. They are deliberately wide: the image is identical, and the medians of the two frames in the existing record are equal to the cycle. A deviation above 0.1 % would already be unexplained and has to be reported even with `PASS`. The limits do not apply to A2. Its deviation is the measured effect of layout and measurement code.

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
| Minimum duration of a call | same; `analyze.py` rejects calls below 31/2 cycles per sample |
| Budget and margin at 48 kHz | same; margin uses the maximum observed |
| Saturated outputs in the timed series | same; recomputed on the PC |
| Numerical error | output hashes and float words of the check phase |
| RAM and Flash | linker map, `arm-none-eabi-size` |

| Block | 16 | 32 | 64 | 128 | 256 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Budget at 216 MHz and 48 kHz, cycles | 72,000 | 144,000 | 288,000 | 576,000 | 1,152,000 |

The budget is `216 MHz / 48 kHz = 4500` cycles per sample. It assumes that the FIR is the only load. The maximum observed is **not** a worst-case execution time: other inputs, interrupts and DMA were not present.

Images built with GNU Arm 15.3.1 use 122,372 bytes of Flash and 18,192 bytes of RAM at 216 MHz. This includes all kernels, vectors and test code, so it is not the cost of one filter.

## Images

| Image | SHA-256 of the ELF | Checked |
| --- | --- | --- |
| Experiment 001, 216 MHz | `093bd555dd25435124edc791f39aa7b39feec0d7fea83efee59d544393e401c4` | local file equals the committed manifest |
| Experiment 003, used by 004, restore image | `d849b656f3a887c4e16657be21e973b83c9126e7674a15e6af63c4a8f3a7fda8` | local file equals the committed manifest |
| Experiment 005, 216 MHz | record at build time | build it from a clean, pushed commit |

The ELF contains debug paths, so its hash depends on the build directory. Record commit, compiler version and hash together.

## Procedure

Run from the repository root in PowerShell and stop at the first failed step. Steps 3 to 10 need approval. Checked without a board: the PowerShell syntax of all blocks, the image hashes, the analyzers and `baseline.py` on recorded or synthetic data. Not checked: everything that talks to the board.

1. Obtain approval for this session. Confirm that no Experiment 004 run is active. Record the connected modules and jumpers.
2. Define the tools and check the images. Build the Experiment 005 image from a clean, pushed commit and record commit, compiler and hash.

   ```powershell
   $programmer = Get-ChildItem "$env:LOCALAPPDATA/stm32cube/bundles/programmer" -Filter STM32_Programmer_CLI.exe -Recurse |
       Select-Object -First 1 -ExpandProperty FullName
   $link = 'port=SWD', 'mode=UR', 'reset=HWrst', 'freq=950'
   $exp001 = 'experiments/001_fir/build/target-216/exp001_fir.elf'
   $exp003 = 'experiments/003_dac_adc/build/target/exp003_dac_adc.elf'
   $exp005 = 'experiments/005_bit_exact_fir/build/target-216/exp005_fir.elf'
   $out = 'experiments/005_bit_exact_fir/captures/board'
   Get-FileHash $exp001, $exp003, $exp005 | Format-Table Hash, Path
   ```

3. Connect and read the CPU identification register. It writes nothing, but it resets the board. Then save the complete Flash twice, outside the repository. The hashes must be equal.

   ```powershell
   $backup = "$env:USERPROFILE/exp005-flash-backup"
   New-Item -ItemType Directory $backup -ErrorAction Stop
   & $programmer -c $link -r32 0xE000ED00 4
   & $programmer -c $link -u 0x08000000 0x200000 "$backup/backup-1.bin"
   & $programmer -c $link -u 0x08000000 0x200000 "$backup/backup-2.bin"
   Get-FileHash "$backup/backup-1.bin", "$backup/backup-2.bin"
   ```

4. Stage A. Program and verify the Experiment 001 image, then capture it with its own analyzer. Press RESET before the second capture and disconnect the supply before the third. The port number can change after a power cycle.

   ```powershell
   & $programmer -c $link -w $exp001 -v -rst
   python experiments/001_fir/scripts/analyze.py --port COMx --elf $exp001 --output "$out/a-1"
   python experiments/001_fir/scripts/analyze.py --port COMx --elf $exp001 --output "$out/a-2"
   python experiments/001_fir/scripts/analyze.py --port COMx --elf $exp001 --output "$out/a-3"
   ```

5. Judge the baseline. Continue only with `stage A: PASS`.

   ```powershell
   python experiments/005_bit_exact_fir/scripts/baseline.py "$out/a-1" "$out/a-2" "$out/a-3"
   ```

6. Program and verify Experiment 005. Capture three runs with the same resets as in step 4. A frame takes about 50 seconds, and a capture may have to wait for the next one. The analyzer refuses to overwrite a board record.

   ```powershell
   & $programmer -c $link -w $exp005 -v -rst
   python experiments/005_bit_exact_fir/scripts/analyze.py --port COMx --output "$out/q15-1"
   python experiments/005_bit_exact_fir/scripts/analyze.py --port COMx --output "$out/q15-2"
   python experiments/005_bit_exact_fir/scripts/analyze.py --port COMx --output "$out/q15-3"
   ```

7. Accept only `TARGET checks PASS`, recheck the stored files, and look at A2 before B to E.

   ```powershell
   python experiments/005_bit_exact_fir/scripts/analyze.py --verify --output "$out/q15-1"
   python experiments/005_bit_exact_fir/scripts/baseline.py "$out/a-1" "$out/a-2" "$out/a-3" --a2 "$out/q15-1"
   ```

8. Optional: repeat steps 6 and 7 with the cache image, in separate directories. Do not pass it to `baseline.py`.
9. Restore Experiment 004 from the backup and read the Flash again. The three hashes must be equal. If the backup is unusable, program `$exp003`.

   ```powershell
   & $programmer -c $link -w "$backup/backup-1.bin" 0x08000000 -v -rst
   & $programmer -c $link -u 0x08000000 0x200000 "$backup/after.bin"
   Get-FileHash "$backup/*.bin"
   & $programmer -c $link -rst
   ```

10. Confirm the Experiment 003 ready record on the UART. Archive logs, hashes and raw records.

An interrupted or failed capture is stored as `INCOMPLETE` or `FAIL` with its raw data. Repeat it in a new directory and report both.

## What this session cannot show

- worst-case execution time, or behavior with interrupts and DMA;
- speed at other optimization levels, compilers or memory layouts;
- energy per sample;
- a fair comparison with an FPGA, which needs transfer overhead and its own board run.
