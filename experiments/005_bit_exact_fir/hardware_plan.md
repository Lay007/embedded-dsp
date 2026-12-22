# Experiment 005 board measurement plan

[Русский](hardware_plan_RU.md) · [Guide](README.md) · [Report](report.md) · [Status](status.md)

**Not executed.** Every step that touches the board needs separate approval. The board currently holds the image used by Experiments 003 and 004.

## Is Experiment 005 comparable with Experiment 001?

Checked against both sources and the disassembly of both 216 MHz images built with GNU Arm 15.3.1.

| Property | Experiment 001 | Experiment 005 | Effect |
| --- | --- | --- | --- |
| Core clock, Flash latency, caches | 216 MHz, 7 wait states, off | same | none expected |
| Optimization flags | `-O2 -ffp-contract=off -fno-fast-math -fno-lto`, `ARM_MATH_LOOPUNROLL` | same | none expected |
| Float kernel instructions | `fir_f32_process`, `arm_fir_f32` | identical | none expected |
| Kernel address modulo 32 | 0 and 20 | 8 and 16 | possible, Flash is read in 32-byte lines |
| Instructions between DWT reads | call through a pointer, `DSB`, `ISB` | same calls, one load less | a few cycles; the empty call shows it |
| Warm-up and repetitions | 8 and 101 | 8 and 1000 | compare the first 101 as well |
| Blocks | 16, 64, 128 | 16, 32, 64, 128, 256 | use the common three |
| Taps of the C float kernel | read from Flash | RAM; `exp001` series uses Flash | measured by `exp001_ram` |
| Taps of the CMSIS float kernel | RAM, reversed | same | none expected |
| Tap values | original binary32 | quantized to Q1.15; `exp001` series uses the original | data-dependent timing is unlikely but not excluded |
| Input | noise | low-pass case; `exp001` series uses the noise | as above |
| Buffers | static, DTCM | static, DTCM, larger state | none expected |
| Output checksum | XOR of samples | rotate and XOR of all bytes | outside the timed interval |

The earlier claim that the harness simply matches Experiment 001 was too strong: the taps of the C float kernel were in different memories.

## Stages

Each comparison should change one factor.

| Stage | Firmware and series | Compared with | Isolates |
| --- | --- | --- | --- |
| A | Original Experiment 001 image, float32 | its recorded results | board, supply and session repeatability |
| A2 | Experiment 005, `exp001`, float32 | A | image layout and measurement code |
| A3 | Experiment 005, `exp001_ram`, C float32 | A2 | tap placement: Flash or RAM |
| B | Experiment 005, `q15_taps`, float32 | A3 for C, A2 for CMSIS | coefficient and input values |
| C | `c_q15` | B, `c_f32` | number format with portable C |
| D | `cmsis_q15`, 31 taps padded to 32 | C and E | library kernel, different rounding |
| E | `dual_q15` | C | two MACs per instruction, same rounding |

D and E differ in algorithm **and** rounding contract. Their cycle ratio is not the price of rounding alone. The block size is a factor inside each stage. A cache build is a separate series and is never compared with A.

If A does not reproduce the record, stop: B to E would not be interpretable. The recorded medians for 16, 64 and 128 samples are 18,205, 70,739 and 140,840 cycles for C and 3,559, 12,641 and 24,745 for CMSIS. Agree on the tolerance before the session. The recorded series themselves vary by up to 0.8 % between minimum and maximum, not counting the first empty call.

## Metrics

| Metric | Source |
| --- | --- |
| Cycles per block and per sample; min, median, p95, p99, maximum observed | `timings` in `summary.json` |
| Median of the first 101 calls | same, for comparison with Experiment 001 |
| Budget and margin at 48 kHz | same; margin uses the maximum observed |
| Saturated outputs in the timed series | same; recomputed on the PC |
| Numerical error | output hashes and float words of the check phase |
| RAM and Flash | linker map, `arm-none-eabi-size` |

| Block | 16 | 32 | 64 | 128 | 256 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Budget at 216 MHz and 48 kHz, cycles | 72,000 | 144,000 | 288,000 | 576,000 | 1,152,000 |

The budget is `216 MHz / 48 kHz = 4500` cycles per sample. It assumes that the FIR is the only load. The maximum observed is **not** a worst-case execution time: other inputs, interrupts and DMA were not present.

Images built with GNU Arm 15.3.1 use 122,388 bytes of Flash and 18,184 bytes of RAM at 216 MHz. This includes all kernels, vectors and test code, so it is not the cost of one filter.

## Images

| Image | SHA-256 of the ELF | Checked |
| --- | --- | --- |
| Experiment 001, 216 MHz | `093bd555dd25435124edc791f39aa7b39feec0d7fea83efee59d544393e401c4` | local file equals the committed manifest |
| Experiment 003, used by 004, restore image | `d849b656f3a887c4e16657be21e973b83c9126e7674a15e6af63c4a8f3a7fda8` | local file equals the committed manifest |
| Experiment 005, 216 MHz | record at build time | build it from a clean, pushed commit |

The ELF contains debug paths, so its hash depends on the build directory. Record commit, compiler version and hash together.

## Procedure

`$programmer` is defined in [Experiment 000](../000_bringup/README.md#swd-programming-and-gdb). Run from the repository root in PowerShell and stop at the first failed step.

1. Obtain approval for this session. Confirm that no Experiment 004 run is active. Record the connected modules and jumpers.
2. Check the hashes of the Experiment 001 and 003 images with `Get-FileHash`. Build the Experiment 005 image and record its hash.
3. Save the complete Flash twice, to two new files outside the repository. The hashes must be equal.

   ```powershell
   & $programmer -c port=SWD mode=UR reset=HWrst freq=950 -u 0x08000000 0x200000 backup-1.bin
   ```

4. Stage A. Program and verify the Experiment 001 image, then capture it with its own analyzer into a new directory.

   ```powershell
   & $programmer -c port=SWD mode=UR reset=HWrst freq=950 -w experiments/001_fir/build/target-216/exp001_fir.elf -v -rst
   ```

5. Compare with the recorded medians. Stop if they differ by more than the agreed tolerance.
6. Program and verify `experiments/005_bit_exact_fir/build/target-216/exp005_fir.elf` with the same options. Capture at least three frames, each into a new directory. The analyzer refuses to overwrite a board record.

   ```powershell
   python experiments/005_bit_exact_fir/scripts/analyze.py --port COMx --output experiments/005_bit_exact_fir/captures/target-216-1
   ```

7. Accept only `TARGET checks PASS`. Then check A2 against A before reading B to E.
8. Optional: repeat steps 6 and 7 with the cache image, in separate directories.
9. Restore Experiment 004: write `backup-1.bin` at `0x08000000` with `-v`, or program the Experiment 003 image. Read the Flash again; its hash must equal the backup.
10. Reset the board and confirm the Experiment 003 ready record on the UART. Archive logs, hashes and raw records.

An interrupted or failed capture is stored as `INCOMPLETE` or `FAIL` with its raw data. Repeat it in a new directory and report both.

## What this session cannot show

- worst-case execution time, or behavior with interrupts and DMA;
- speed at other optimization levels, compilers or memory layouts;
- energy per sample;
- a fair comparison with an FPGA, which needs transfer overhead and its own board run.
