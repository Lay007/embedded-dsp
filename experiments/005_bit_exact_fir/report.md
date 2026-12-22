# Same FIR, Different Numbers: Bit-Exact DSP Across C++, STM32 and FPGA

[Русский](report_RU.md) · [Guide](README.md) · [Numeric contract](numeric_contract.md) · [Status](status.md) · [Board plan](hardware_plan.md)

## Summary

- C, C++, a dual-MAC Cortex-M7 kernel and three RTL schedules produce identical Q1.15 outputs on all 40 cases when they share one rounding contract.
- Every observed difference between correct implementations comes from the rounding rule. Four rules are in use across the three repositories and CMSIS-DSP.
- Random full-scale tests did not detect a wrong nearest rule in 1,671 outputs. Constructed ties did.
- In CMSIS-DSP 1.16.2, the C fallback for `SMLALD` overflows for one input pattern and gives a full-scale error on a PC. The Arm instruction is not affected. Version 1.18.0 contains a fix.
- Board timing is missing. This report makes no claim about Q15 speed on STM32 or about FPGA against MCU performance.

## Evidence

| Check | Level | Result |
| --- | --- | --- |
| Generator and independent recomputation, 40 cases, 5,196 outputs, 4 profiles | HOST | PASS |
| C++ batch Q15 and float32: MSVC 19.52, GCC 13.3, AVX2 build, ASan/UBSan | HOST | PASS |
| Five C kernels, 4,400 streams per run: GCC 13.3, Clang 22.1, MSVC, ASan/UBSan | HOST | PASS |
| Same suite as Cortex-M7 instructions, GCC 13.2 and ST GCC 15.3 images | HOST, emulated | PASS |
| RTL, Icarus 12.0, all rounding rules: 249,408 outputs | RTL simulation | PASS |
| RTL, Vivado XSim 2020.1: 249,408 outputs; Verilator 5.020: 86,868 | RTL simulation | PASS |
| RTL with a randomized scoreboard: 260,025 outputs, 2,578 resets with samples in flight, 4,945 during a stall | RTL simulation | PASS |
| Benchmark code as Cortex-M7 instructions: 42 series, checksum of every timed output recomputed | HOST, emulated | PASS |
| Injected defects: 14 of 14 in C and tooling, 5 of 5 in C++, 9 of 9 in RTL | HOST and RTL simulation | detected |
| 18 routed variants on xc7z020clg400-2 | post-route, out of context | 15 meet setup at 10 ns |
| Firmware on STM32F767ZI | TARGET | NOT RUN |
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

The same check found more gaps: flags given as strings were accepted, CMSIS probes could be missing, and data after the first frame was ignored. The RTL runner also kept an old PASS after a failure. The old checksum XORed equal blocks an even number of times, so most of the timed outputs cancelled. The Experiment 001 C kernel read its taps from Flash and this firmware from RAM; the [board plan](hardware_plan.md) now separates that factor.

One new test was weak itself. The first version of the aliasing test passed with the defect put back, and only the [mutation run](results/mutation.json) showed it.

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
- *Coefficient bits.* A single tap with 1, 2, 3 or 4 fraction bits gives -102.6, -109.5, -119.3 and -123.0 dBFS. For the low-pass filter with 10 or more bits the rules differ by less than 0.4 dB.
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

Execution time is **not measured**. The 16-bit state halves sample memory. A CMSIS Q15 filter with 31 taps executes 32.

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

**Open.** The data give FPGA schedules only: at the 10 ns constraint, the routed 31-tap pipeline can accept one sample per clock and the folded version one per 35 clocks. An honest comparison needs measured Q15 cycles, transfer overhead, power and the real system clock.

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
| 5. The compliant dual-MAC kernel is close to CMSIS Q15 in cost | Not tested |

## Limitations

- Emulation covers instruction results, not timing, caches or peripherals. The cycle numbers it writes are placeholders.
- The mutation score covers the listed defects only. It is not a measure of all possible defects.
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
| Cycles per sample against block size, five kernels | target run | missing |
| MCU and FPGA throughput at equal numeric contract | target runs | missing |
