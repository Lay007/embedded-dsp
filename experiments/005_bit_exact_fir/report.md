# Same FIR, Different Numbers: Bit-Exact DSP Across C++, STM32 and FPGA

[Русский](report_RU.md) · [Guide](README.md) · [Numeric contract](numeric_contract.md) · [Status](status.md) · [Board plan](hardware_plan.md) · [Board results](board_results.md)

## Summary

- C, C++, a dual-MAC Cortex-M7 kernel and three RTL schedules produce identical Q1.15 outputs on all 40 cases when they share one rounding contract.
- Every observed difference between correct implementations comes from the rounding rule. Four rules are in use across the three repositories and CMSIS-DSP.
- Random full-scale tests did not detect a wrong nearest rule in 1,671 outputs. Constructed ties did.
- In CMSIS-DSP 1.16.2, the C fallback for `SMLALD` overflows for one input pattern and gives a full-scale error on a PC. The Arm instruction is not affected. Version 1.18.0 contains a fix.
- On the STM32F767ZI at 216 MHz without caches, all Q15 outputs are bit-exact. At block 256 a sample costs 134.5 cycles in CMSIS-DSP Q15, 187.0 in CMSIS float32, 366.0 in the dual-MAC kernel, 971.3 in portable C float32 and 1,004.1 in portable C Q15. Reading the code from Flash explains these times better than the arithmetic does, see the [board results](board_results.md).
- This report makes no claim about FPGA against MCU performance.

## Evidence

| Check | Level | Result |
| --- | --- | --- |
| Generator and independent recomputation, 40 cases, 5,196 outputs, 4 profiles | HOST | PASS |
| C++ batch Q15 and float32: MSVC 19.52, GCC 13.3, AVX2 build, ASan/UBSan | HOST | PASS |
| Five C kernels, 4,400 streams per run: GCC 13.3, Clang 22.1, MSVC, ASan/UBSan | HOST | PASS |
| Same suite as Cortex-M7 instructions, GCC 13.2 and ST GCC 15.3 images | HOST, emulated | PASS |
| RTL, Icarus 12.0, all rounding rules: 249,408 outputs | RTL simulation | PASS |
| RTL, Vivado XSim 2020.1: 249,408 outputs; Verilator 5.020: 86,868 | RTL simulation | PASS |
| RTL with a randomized scoreboard: 263,688 outputs, 2,569 resets with samples in flight, 4,948 during a stall | RTL simulation | PASS |
| Benchmark code as Cortex-M7 instructions: 42 series, hash of every timed output recomputed | HOST, emulated | PASS |
| Injected defects: 40 of 40 in C and tooling, 5 of 5 in C++, 10 of 10 in RTL | HOST and RTL simulation | detected |
| Execution trace of the unmodified 216 MHz board image: 34,000 measured kernel calls in 42 series | HOST, emulated | PASS |
| Broken benchmark images, GCC 13.2 and ST GCC 15.3 | HOST, emulated | 34 of 35 detected or refused, 1 only by chance |
| Board procedure with simulated programmer, Flash and serial port | HOST | PASS |
| 18 routed variants on xc7z020clg400-2 | post-route, out of context | 15 meet setup at 10 ns |
| Firmware on STM32F767ZI, three independent runs, 0 Q15 mismatches | TARGET | PASS |
| Experiment 001 image on the same board, three independent runs, deviation from the record 0.0 % | TARGET | PASS |
| RTL on an FPGA board | TARGET | NOT RUN |

RTL counts include four handshake patterns per case. [Summaries](results/), RTL reports in zynq-sdr-course under `reports/fpga/fir-q15-stream*`.

## Independent review

An external review of the first published revision returned **FIX** with five findings. All five were reproduced before any change.

| Finding | Reproduction | Correction |
| --- | --- | --- |
| The analyzer ignored the exit code | A program with valid output and exit code 7 was reported as PASS | The process result is part of the verdict |
| Two pass hashes were not required | Records with one or three equal hashes were accepted | Exactly two equal, well-formed hashes |
| An old PASS summary survived a later failure | A truncated second run left `summary.json` with PASS | `INCOMPLETE` first, atomic replacement, SHA-256 of the raw record |
| The benchmark read float and int16_t outputs through `uint32_t *` | Undefined by C11 6.5p7. A small example returns stale data with GCC and Clang at `-O2`; UBSan is silent | `memcpy`, including short tails |
| Exact 32767 was counted as saturated | Nearest rounding clips only from 32767.5 | Counts from the unclipped rounded value, per profile and side |

The stale read did not happen in the reviewed 216 MHz image: its disassembly loads every word after the kernel call. The saturation error changed no saved number, because the recordings do not reach the limits.

The same check found more gaps: flags given as strings were accepted, CMSIS probes could be missing, and data after the first frame was ignored. The RTL runner also kept an old PASS after a failure. The old checksum XORed equal blocks an even number of times, so most of the timed outputs cancelled. Its replacement was still not sufficient, as the second review showed. The Experiment 001 C kernel read its taps from Flash and this firmware from RAM; the [board plan](hardware_plan.md) now separates that factor.

One new test was weak itself. The first version of the aliasing test passed with the defect put back, and only the [mutation run](results/mutation.json) showed it.

### Second review

The corrected revision was reviewed again. The first five corrections held. The verdict was **FIX** once more, with four findings, a gap in the RTL scoreboard and a counterexample to one conclusion of the rounding study. All were reproduced.

| Finding | Reproduction | Correction |
| --- | --- | --- |
| The benchmark checksum was the same with and without the measured calls | Arm images that filter only during the warm-up passed with all 42 checksums unchanged | Nonlinear hash with call numbers, inverted output buffer, 18 broken images as a permanent test |
| Impossible CMSIS probe counters were accepted | 331 or 999 mismatches out of 330 samples | Every counter is compared with the value derived from the vectors |
| A failed frame could hide behind a good one | `{ "type":"end","pass":false}` with one extra space, or another field order | Records are judged after parsing; every complete frame is examined |
| Modes that a program does not have were accepted | A board record with `negative_control` passed without timing | Table of programs, modes and sources |

**Why the checksum failed.** The benchmark repeats one input block, so after at most two calls the output block repeats too. The checksum rotated by one bit per 32-bit word and XORed the word in. For a block of `W` words this is

```text
S[k+1] = ROL(S[k], W) xor C
```

with a constant `C`. The step is linear. After `2p` calls, where `p = 32 / gcd(W, 32)`, every contribution of `C` has entered twice and the state returns to its start:

| Block | float32: W, period | Q15: W, period |
| ---: | --- | --- |
| 16 | 16, 4 | 8, 8 |
| 32 | 32, 2 | 16, 4 |
| 64, 128, 256 | 64 to 256, 2 | 32 to 128, 2 |

All periods divide 1000. The 1000 measured calls therefore left the checksum exactly where the eight warm-up calls had put it. With zeros instead of outputs the state only rotates by `1000·W` bits, a multiple of 32, and is again unchanged. The first version of the checksum was plain XOR; adding the rotation shortened the list of cancelling lengths but not enough. The unit test compared the firmware formula with a second implementation of the same formula. It could show that both agree, not that the formula notices anything.

**What replaced it.** Hashing alone is not enough. The input repeats, so a skipped call leaves the correct output of the previous call in memory, and a perfect hash would accept it. Three measures work together:

1. Before each call, every byte of the output buffer is complemented. A sample that is not stored differs from the expected one, whatever its value.
2. After each call, FNV-1a continues over the call number and all output bytes. Each step maps different states to different states, so a single wrong byte always changes the result. Several wrong bytes can collide only by chance, at about 2^-32.
3. The cycle array is cleared before each series, and a zero is rejected.

All of this runs outside the interval between the two counter reads. An earlier version of this report said that the instructions inside the interval did not change. That was wrong; the [third review](#third-review) has the corrected comparison. RAM use grew by 8 bytes with ST GCC 15.3 and Flash use is practically equal.

**Broken images.** Each was compiled for the Cortex-M7, executed in Unicorn and judged by the unchanged analyzer ([data](results/firmware_mutation.json)). 34 of the 42 series contain a filter; the other eight time an empty call.

| Defect in the measured calls | Series with a wrong hash | Result |
| --- | ---: | --- |
| M1 zeros instead of the filter after the warm-up | 42 | detected |
| M2 no call after the warm-up, output untouched | 34 | detected |
| M3, M4, M5 first, last or one middle call missing | 34 | detected |
| M6 every second call replaced by zeros | 42 | detected |
| M7 lowest bit of one sample in one call | 42 | detected |
| M8 last sample of the block not stored | 34 | detected |
| M9 state cleared between blocks | 34 | detected |
| M10a every call returns the previous block | 42 | detected through the warm-up |
| M10b the same only after the warm-up | 0 | not visible in the data: both blocks are equal |
| M10c one kernel returns its previous block | 5 | detected, also by the numeric checks with changing input |
| M11a, M11b, M11c 999 calls, 1001 calls, wrong call number | 42 | detected |
| M11d first time not stored | 0 | detected by the zero |
| M12 wrong coefficients | 34 | detected |
| M13 copy of a saved correct block instead of the filter | 0 | not visible in the data |

M10b and M13 leave the empty series alone. When the same defect is in the shared loop and hits those as well, their changing contents expose it.

**What this did not show.** The hash proves that the right output was in memory after every call. It does not prove which instructions produced it. M10b and M13 passed because nothing in the data differs. The third review took up exactly this gap.

**RTL.** A folded filter that ignored its oldest coefficient passed the randomized scoreboard with all three seeds at 127 taps and with two of three at 31. Random resets and the clock budget never let the long history fill. The bench now starts with 2 × TAPS + 4 samples without a reset and counts outputs that depend on the oldest coefficient. The production RTL is unchanged.

### Third review

The third review returned **FIX** with four findings. All were reproduced on the reviewed revision before any change.

| Finding | Reproduction | Correction |
| --- | --- | --- |
| D10 stage A could pass without measurements | Three logs of 15 bytes beside an old summary, and one frame copied into three files, gave `stage A: PASS, 3 runs` | Raw logs are the only source. Each capture is registered; independence follows from the frame counter, reset flags and times |
| D11 a PASS did not need the filter to run | Images M13 and M14 called no kernel in 34,000 measured intervals and passed | The emulator traces every timed interval |
| D12 impossible values in board records | Sequence -1, a text as reset flags, `true` as block size, filters as fast as the empty call | Exact fields, types and ranges for every record; impossible and suspicious durations are separated |
| D13 a wrong statement about the timed interval | The disassembly of the two revisions differs | Corrected comparison below |

**The computation that was not there.** The unchanged firmware and two broken images, observed at the kernel entries. The counts are the same with GCC 13.2 and ST GCC 15.3:

| | Good image | M13 | M14 |
| --- | ---: | ---: | ---: |
| Filter calls during the warm-up | 272 | 272 | 272 |
| Filter calls in measured intervals | 34,000 | 0 | 0 |
| Counter reads | 84,672 | 84,672 | 84,672 |
| Correct hashes of timed outputs | 42 of 42 | 42 of 42 | 42 of 42 |
| Output bytes in a measured call written by | the kernel | `memcpy` | nobody |
| Verdict before the correction | PASS | PASS | PASS |
| Verdict now | PASS | FAIL | FAIL |

M13 copies a saved block. M14 skips both the inversion of the buffer and the call, so the old output stays correct. Every measure of the second review looks at data, and the data are right.

**What the trace adds.** The firmware is not changed; the emulator observes it. The unmodified 216 MHz board image can be traced too. Each interval must contain one entry of the declared kernel between two counter reads, with the right buffers and length. Each reported time must belong to its interval. In four calls of each series every instruction is examined and the products are counted: 31 per sample, and 32 for CMSIS Q15 with its padded tap. The first version replayed these calls in a second emulator; the [fourth review](#fourth-review) showed why that was wrong. 15 further broken images ([data](results/firmware_mutation.json)) leave all outputs correct:

| Defect, all timed outputs correct | Series with a wrong trace | Result |
| --- | ---: | --- |
| M15 other kernel with the same results; the declared one is missing in the image | | refused, `INCOMPLETE` |
| M16 names of two kernels exchanged | 10 | detected |
| M17 one measured call replaced by a saved block | 34 | detected |
| M18 extra call between two intervals | 42 | detected |
| M19, M20 call before or after its interval | 42 | detected |
| M21, M22 additional or missing counter read | 42 | detected |
| M23 times stored in the reverse order | 42 | detected |
| M24 one call exchanged between two series | 10 | detected |
| M25 taps read from RAM instead of Flash | 3 | detected |
| M26 kernel entered, but it copies its last block | 5 | detected in the sampled calls |
| M28 private copy of the right kernel | 5 | refused: the call cannot be identified |
| M27 as M26, in one call of a series | 0 | found only by chance, in about 1 of 100 images |

M10b, M13 and M14 are now detected, each in 34 series. No mutant of this list is equivalent to the original. M28 computes correctly and is refused on purpose.

**What remains open.** Entering a kernel does not prove its whole computation. A shortcut inside a kernel in a call outside the sample stays hidden in the emulator, as M27 shows. On a board such a call would be the minimum of its series and shorter than its multiplications allow. That check has only seen synthetic records. The trace itself describes the emulated run, not the board run; both use the same image, identified by its SHA-256.

**The timed interval, corrected.** The revisions `ea08409` and `e2ee206` were rebuilt and compared ([data](results/image_comparison.json)):

| Property | GCC 13.2 | ST GCC 15.3 |
| --- | --- | --- |
| Instructions in the interval, old and new | 9 and 9 | 9 and 9 |
| Identical bytes | no | no |
| Same operations in the same order | yes | yes |
| Literal loads from Flash | 2 and 2 | 3 and 3 |
| Stack accesses | 0 and 0 | 0 and 0 |
| Start of the interval modulo 32 | 22, 20 | 16, 10 |
| Address of `arm_fir_f32` modulo 32 | 24, 16 | 16, 28 |
| Address of `arm_fir_q15` modulo 32 | 16, 8 | 24, 4 |
| Address of `cycle_counter_read` modulo 32 | 20, 12 | 4, 16 |

Only registers, literal offsets and addresses changed. All five kernels execute the same operations; the portable ones stayed at their addresses. The Flash is read in lines of 32 bytes with the accelerator off, so the new addresses can change the cycles, mainly for the CMSIS kernels. Equal speed is an assumption that a disassembly cannot support. Nothing had been measured with the old image, so no result is affected. The code was not changed to restore the old addresses, because every later edit would move them again.

**Emulator.** While testing the trace under load, 7 of 14 parallel runs of a good image ended early. The built-in timer of Unicorn 2.1.4 was the trigger: without it all 14 runs finished. The records were `INCOMPLETE`, never PASS. The time limit is now enforced from outside the emulator.

### Fourth review

The fourth review returned **FIX** with five findings, D14 to D18. All were reproduced on the reviewed revision `7e9a10d` before any change.

| Finding | Reproduction | Correction |
| --- | --- | --- |
| D14 the replayed call took another path than the original one | Image M29 passed. Its kernel copies its last block unless the cycle counter starts at zero. The original calls had no product, the replayed ones had all | The sampled calls are observed in the original run. Nothing is replayed |
| D15 the board procedure was not bound to one device | With a second simulated board, `program` wrote to it and `restore` gave it the backup of the first one | One recorded ST-LINK and microcontroller; ids checked before and after each write |
| D16 a changed calendar created independent runs | One running board, PC clock moved by 30 s: `stage A: PASS` | Only the frame counter and the reset flags prove a new start |
| D17 the analyzer did not know which calls had to be sampled | 126 of 168 observations were enough for PASS | The analyzer derives the exact list from the image and the series and compares it |
| D18 an error message with another spacing was missed | `Error : reset failed` with exit code 0 gave `step program: done` | Any line starting with `Error` and a colon, both streams, any exit code; time limit |

**Two executions that were not the same.** The previous version copied registers and memory at the kernel entry and executed the call again in a second emulator, instruction by instruction. The copy did not contain the peripherals. In the second emulator the DWT cycle counter was zero. A kernel that asks the counter whether it is measured can therefore behave well exactly where it is examined:

| Image M29, GCC 13.2 | Products in the sampled calls of `c_q15`, blocks 16 to 256 | Verdict |
| --- | --- | --- |
| Reviewed revision, replayed calls | 496, 992, 1984, 3968, 7936 | PASS |
| Now, original calls | 0 in the first sampled call | FAIL |

Three corrections were compared with one image:

| Method | Time | M29 | Property |
| --- | ---: | --- | --- |
| Observe the sampled calls where they happen | 13.0 s | detected | no state to copy; used now |
| Replay with the counter restored | 12.3 s | detected | needs a complete list of all state, which cannot be proven complete |
| Record all 58.6 million basic blocks in the timed intervals | 51.3 s | not run | would also cover calls outside the sample; kept as a possible extension |

The good images execute the same instructions, multiplications and products as in the earlier records. Observation changes only how the emulator splits the code into blocks, not the state the firmware can read. A kernel that reads a system register the emulator does not model, for example SysTick (M30), ends the run as `INCOMPLETE`.

**The sample.** The first and the last call of each series and two between them are observed, 168 in total. The two are drawn without replacement from SHA-256 of the image hash and the number of the series. Emulator and analyzer implement this rule separately. The analyzer reads the image hash from the ELF, not from the record. A missing, repeated, extra or exchanged call is a `FAIL`.

**What each level of evidence supports.**

| Evidence | Shows | Does not show |
| --- | --- | --- |
| Hash of every output | the right data were in memory after each call | who wrote them |
| Kernel entries in every interval | the declared kernel was called, with the right arguments | what it computed |
| Instructions of 168 calls | these calls computed every product and stored every byte | the other 33,832 calls (M27) |
| Trace of the board image | the behavior of this image in the emulator | the behavior on the board |
| Durations on a board | a call was not shorter than its multiplications allow | that it executed them |

**Error messages.** ST documents the options and the output formats of the programmer, but no list of error formats or exit codes was found in UM2237 Rev 21. The program itself (2.24.0) contains both `Error: ` and `Error : `. The other variants in the tests are synthetic. Missing messages are covered by checks of the result: every write is read back and compared.

### Regression review of the fourth corrections

An independent regression review of `6512e7d` was done with Codex. It covered only the mechanisms changed for D14 to D18 and used no board.

| Checked | Outcome |
| --- | --- |
| The former M29 ELF | detected |
| Trace of the good image | 34,000 timed calls traced correctly, 168 of them observed by instruction |
| The two implementations of the call selection | equal for 20,000 examples |
| Shortened trace; trace of another ELF | rejected |
| Exchanged unique id of the microcontroller | write blocked |
| Changed PC clock | no false PASS any more |
| `Error : reset failed` with exit code 0 | the step stops |
| `Error while resetting target` with exit code 0 from `-rst` during `restore` | **defect**: `step restore: done` |

The last row was the rest of D18: the pattern required a colon after `Error`. It was reproduced with the simulated programmer and corrected in `868c186`; `test_failed_reset_without_a_colon` failed before the correction. The contents of the Flash were not at risk, because `restore` compares them separately. Only the statement that the board had been reset was wrong. The correction itself has been checked only by our own tests. The review did not repeat the earlier full audits, and it does not cover the real programmer, ST-LINK, port or board.

## Which differences were found

### Rounding

| Rule | 117 original outputs | 5,196 outputs |
| --- | ---: | ---: |
| ties to even | 2 | 67 |
| ties toward +∞ | 2 | 63 |
| floor | 43 | 1,730 |

The counts are differences from ties away from zero. The two nearest rules differ from the reference in different samples of the `ties` case: 0 and 1 for even, 1 and 3 for up. Equal mismatch counts therefore do not imply equal rules.

The unchanged four-tap course RTL was driven with the shared vectors. It matches the `half_up` profile in all 914 applicable outputs. Against the reference contract it first differs at `ties[1]`, giving 0 instead of -1. That is the behavior its lab documents.

### CMSIS-DSP

`arm_fir_q15` matches the `floor` profile in every output on Cortex-M7 instructions. Two properties matter to users; only the second is a library defect:

1. **Odd tap count, unsupported by the library.** The `arm_fir_init_q15` documentation requires an even count of at least four. The Arm build enforces this and rejects 31 taps. The generic build returns success and never applies the newest-sample tap `h[0]`. In the probe, 296 of 330 outputs were wrong and all 330 equaled the sum without `h[0]`. The caller violates the contract here; the library only fails to report it. A 32-tap filter with a zero for the *oldest* sample is exact. This is the first element of the time-reversed array. A zero at the end of that array instead delays the output by one sample, which the symmetric example in the CMSIS documentation does not reveal. The `cmsis_padding` test checks both cases.
2. **C fallback for SMLALD, a library defect.** For builds without DSP instructions, `none.h` adds two 32-bit products before widening. Two products of `(-32768)^2` give 2^31, which overflows; UBSan reports this together with left shifts of negative values. With loop unrolling on a PC, `legacy_wide_sum` then returns -32768 instead of 32767. Emulated Cortex-M7 code returns the exact 2^31. A PC test of this path is thus not evidence about the target. According to the [upstream issue](https://github.com/ARM-software/CMSIS-DSP/issues/319), cores without the DSP extension are affected too. The defect is present through 1.17.1 and absent in 1.18.0. This experiment stays on the pinned 1.16.2: the host suite uses the scalar path, and an option reproduces the defect.

## Research questions

### 1. Why do identical algorithms give different numbers?

The equation leaves out the rounding rule, the point where rounding happens, overflow behavior, coefficient order, initial state and tail. In this set only the rounding rule separated correct implementations. The CMSIS cases show that build configuration can change the result of the same source as well.

### 2. When is bit-exact equality needed?

It is useful when one implementation is the reference for another, for example C++ against RTL. A single wrong LSB is then a definite signal rather than a tolerance question. It is not a quality measure: with the Experiment 001 filter, quantizing the taps changed the replayed ADC results by about 1 to 1.5 LSB, more than any nearest rounding rule can.

### 3. How does rounding affect bias and spectrum?

Mean error in LSB for 262,144 random samples (standard error about 0.0006):

| Taps | Ties | half_away | half_even | half_up | floor |
| --- | ---: | ---: | ---: | ---: | ---: |
| 31-tap low-pass | 0.002 % | -0.0005 | -0.0005 | -0.0005 | -0.4996 |
| 4, 12, 12, 4 × 1024 | 12.4 % | -0.0006 | -0.0010 | +0.0616 | -0.4376 |
| single 0.5 | 50.0 % | -0.0008 | -0.0002 | +0.2498 | -0.2498 |

If the products have `b` significant fraction bits below the output LSB, uniformly distributed, the bias is `2^-(b+1)` LSB for half_up and `2^-(b+1) - 1/2` for floor. The rows correspond to `b` = 15, 3 and 1. The choice between nearest rules matters for coarse coefficients and hardly at all for full-precision ones.

For a coherent half-scale sine through the low-pass filter, floor adds a DC line at -96.3 dBFS; the nearest rules add none. The single 0.5 tap is less favorable to the reference contract. Ties away from zero have no DC error there, but add an error at the signal frequency of -102.6 dBFS, since the rounding direction follows the sign. With ties to even the error at the signal frequency is -139.8 dBFS, and the largest line, -120.2 dBFS, lies elsewhere in the spectrum. **The contract was chosen for compatibility with existing C and C++ code, not because it is the best rule.**

**Where -102.6 dBFS comes from.** With one tap of 0.5 every odd input sample is a tie. Ties away from zero adds half an LSB with the sign of the signal, so the error is `0.5·sign(x)` on odd samples and zero elsewhere. Its component at the signal frequency has the one-sided power

```text
2 · (0.5 / 32768 · mean(odd · |sin|))^2
```

With 53.8 % odd samples this gives -102.5868 dBFS, equal to the measured value. If exactly half of the samples were odd and independent of the phase, the mean would be 1/π and the line -103.26 dBFS. Here 0 dBFS is a constant 1.0, so a full-scale sine is -3.01 dBFS.

**What it depends on** ([sweeps](results/rounding_study.json)):

- *Amplitude.* From 1.0 down to 0.001 of full scale the line stays between -103.5 and -102.6 dBFS. It does not follow the signal, so its relative weight grows for weak signals.
- *Coefficient bits.* A single tap with 1, 2, 3 or 4 fraction bits gives -102.6, -109.5, -119.3 and -123.0 dBFS. The low-pass filter is treated below.
- *Low-pass coefficients with 6 to 15 bits at eight frequencies.* Largest difference between the two rules, in dB, with the error level in dBFS:

  | Bits | Fundamental | Largest line except DC | Harmonics 2 to 10 |
  | --- | --- | --- | --- |
  | 6 to 15 | 18.73 near -140 | 1.35 near -120 | 1.71 near -122 |
  | 10 to 15 | 4.33 near -137 (11 bits, 101 cycles) | 0.50 near -120 (10 bits, 1 cycle) | 0.44 near -121 |
  | 12 to 15 | 0 | 0 | 0 |

  An earlier version of this report claimed less than 0.4 dB from 10 bits on. It had tested 10, 12 and 15 bits at one frequency. At 11 bits the fundamental is -135.35 dBFS with ties away from zero and -139.67 with ties to even. Such a difference hardly matters in practice, because the total error is near -101 dBFS, but it refutes the claim. RMS error is equal for both rules in every cell and the mean error is zero. The zeros from 12 bits on hold for this grid and are not a bound.
- *Frequency and phase.* In a coherent record, any cycle count coprime with the length only reorders the same samples. The result then depends on phase alone, here by about 1 dB. Short periods are special: at Fs/10 and Fs/4 this tone has no ties, and at Fs/8 both rules give -102.4 dBFS.
- *Input statistics.* For a positive input and the 0.5 tap, ties away from zero has a mean error of +0.25 LSB, ties to even about zero. For symmetric inputs neither has a measurable mean.

**Is ties to even always better? No.** Without saturation both rules have the same RMS error, since a tie costs half an LSB either way. Over 2,000 random tones with a 0.5 tap:

| Metric | even worse | away worse | equal |
| --- | ---: | ---: | ---: |
| Error at the signal frequency | 1 | 1,989 | 10 |
| Largest line except DC | 113 | 1,876 | 11 |
| Harmonics 2 to 10 | 566 | 1,424 | 10 |
| DC | 14 | 11 | 1,975 |

The alternating input +1, -3 with the same tap gives a mean of -0.5 LSB with ties to even and 0 with ties away from zero. Ties to even is the better default for tones through coarse taps, not a universal rule.

For the 31-tap filter and a half-scale tone, the error parts are -107.5 dBFS RMS for input quantization, -113.4 for coefficient quantization and -101.0 for output rounding. Nothing saturates, and the implementation error is zero on the tested streams.

### 4. What does moving from float32 to Q15 cost?

Accuracy: the float32 kernels stayed within 2.7e-7 of the exact result. Nearest Q15 rounding contributes up to 1.5e-5, half an LSB. Quantizing these taps changes the response by at most 1.0e-4 and leaves the peak stopband level near -50.3 dB.

Code size of the processing functions, ST GCC 15.3.1, `-O2`:

| Kernel | Flash, bytes |
| --- | ---: |
| C float32 | 188 |
| CMSIS float32 | 1,226 |
| C Q15 | 320 |
| dual-MAC Q15 | 436 |
| CMSIS Q15 | 748 |

Execution time in cycles per sample at block 256, median, 216 MHz, caches and Flash accelerator off:

| | float32 | Q15 | Q15 against float32 |
| --- | ---: | ---: | --- |
| Portable C | 971.35 | 1,004.08 | 3.4 % more |
| CMSIS-DSP | 186.98 | 134.50 | 28.1 % less |
| dual-MAC | | 366.00 | |

So Q15 brings speed only together with a kernel that uses it. These numbers belong to this image and configuration; all blocks, limits and the analysis are in the [board results](board_results.md).

The 16-bit state halves sample memory. A CMSIS Q15 filter with 31 taps executes 32.

### 5. How does accumulator width affect FPGA resources?

31 taps, routed, 10 ns clock:

| ACC_W | Folded LUT / FF / DSP | Pipelined LUT / FF / DSP |
| ---: | ---: | ---: |
| 36 (minimum) | 249 / 46 / 1 | 69 / 471 / 46 |
| 40 | 257 / 46 / 1 | 78 / 471 / 46 |
| 48 | 273 / 46 / 1 | 93 / 471 / 46 |
| 64 | 369 / 110 / 1 | 1,561 / 1,926 / 31 |

Up to 48 bits the sum stays inside the DSP48E1, so extra width costs only rounding and saturation logic. At 64 bits the adders move to fabric. A minimal accumulator saves little here; exceeding the DSP width is expensive. One bit below the minimum failed the stress case for 4, 9, 31, 63 and 127 taps in every architecture. The fixed low-pass taps need only 32 bits by the coefficient bound; this was calculated, not simulated.

Rounding logic for the folded filter took 215 LUT with floor, 216 with half_up and 249 with half_even or half_away.

### 6. When is an FPGA justified compared with an MCU?

**Open.** The data give FPGA schedules only: at the 10 ns constraint, the routed 31-tap pipeline can accept one sample per clock and the folded version one per 35 clocks. The MCU cycles are now [measured](board_results.md). An honest comparison still needs the FPGA on a board, transfer overhead, power and the real system clock.

### 7. How should sequential and parallel architectures be compared?

Require identical outputs first. Then report latency and initiation interval separately, at a clock that meets timing, for the same boundary. The parallel 31-tap schedule has the lowest latency in clocks but misses 10 ns by 41 ns, so its one-clock figure cannot be converted to a rate at 100 MHz. For the MCU, state the block size because its first output waits for the block.

## Experiment 003 recordings

The three committed ADC records passed the original analyzer. The conversion is `x_q15 = 8 · code`, an exact representation of code/4096 without offset removal. All 12,288 outputs were computed on the PC.

| Record | Ties | Different with half_even / half_up | With floor | Coefficient error, mean / max LSB |
| --- | ---: | ---: | ---: | ---: |
| step | 2 | 1 / 0 | 2,041 | 1.25 / 1.52 |
| 1 kHz | 1 | 1 / 0 | 2,020 | 1.00 / 1.05 |
| two-tone | 0 | 0 / 0 | 2,082 | 1.00 / 1.07 |

With real unipolar input the rounding contracts are nearly indistinguishable except for floor. Most of the coefficient error is a gain error: the quantized taps sum to 1.000061. These values say nothing about the analog path.

## Hypotheses

| Hypothesis | Result |
| --- | --- |
| 1. The rounding rule explains all differences | Held for correct builds. Refuted as a general statement by the CMSIS-DSP `SMLALD` fallback, and by an odd tap count outside the documented contract |
| 2. Random full-scale tests detect a wrong nearest rule | Refuted: 0 differences in the `random_*` cases |
| 3. `32 + floor(log2 M)` bits are sufficient and necessary | Held for 4, 9, 31, 63 and 127 taps in simulation, and by proof |
| 4. Partition, gaps and stalls do not change results | Held in the tested patterns |
| 5. The compliant dual-MAC kernel is close to CMSIS Q15 in cost | Refuted for the measured configuration: 2.4 to 2.7 times more cycles |

## Limitations

- Emulation covers instruction results, not timing, caches or peripherals. The cycle numbers it writes are placeholders.
- The mutation score covers the listed defects only. It is not a measure of all possible defects. All four reviews found defects that the tests of their time had accepted.
- The execution trace exists only in the emulator. It covers every kernel entry, but the arithmetic of only four calls in 1000. On the board, lower limits of the duration are the only evidence of execution, and all three runs passed them without a finding.
- The limits of stage A at 1 and 3 % remain a convention. The second session deviated by 0.0 %, but it holds only two different positions of SysTick, see the [board results](board_results.md#between-the-runs).
- The board was measured with caches and Flash accelerator off and with one code placement. The ratios between the kernels can change with either.
- Routing is out of context with zero external delays. All variants show input hold violations in this model, so none has full timing closure. The parallel schedule also fails setup at all three lengths. One clock constraint was used; there is no Fmax claim.
- Vectors are finite. Outside them, the width formula is supported by a proof and the kernels by review and sanitizers.
- Verilator covered alternative rounding rules only at 1 and 4 taps. Questa could not run because of its license.
- All tests use real-valued signals and little-endian byte order.
- CI on GitHub passed in embedded-dsp and zynq-sdr-course. The cpp-dsp-showcase workflows do not start for feature branches, so its tests ran only locally.

## Planned figures and tables

| Item | Source | State |
| --- | --- | --- |
| Transfer curves of four rounding rules around ±0.5 LSB | contract | data available |
| Bias against fraction bits, measured and predicted | `numeric_study.json` | data available |
| Error spectra for coarse and full-precision taps | `numeric_study.json`, `rounding_study.json` | data available |
| LUT and DSP against accumulator width | `fir-q15-stream.json` | data available |
| Latency, interval and slack by schedule | `fir-q15-stream.json` | data available |
| Cycles per sample against block size, five kernels | [board results](board_results.md#cycles) | data available |
| MCU and FPGA throughput at equal numeric contract | target runs | missing |
