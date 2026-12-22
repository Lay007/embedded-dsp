# Experiment 005 numeric contract

[Русский](numeric_contract_RU.md) · [Guide](README.md) · [Plan](plan.md)

## Reference profile

For `M` taps `h` and `N` input samples `x`, both signed Q1.15 integers:

```text
acc[n] = sum(h[k] * x[n-k], k = 0..M-1),  x[i] = 0 for i < 0 and i >= N
y[n]   = sat16(round(acc[n] / 2^15)),     n = 0..N+M-2
```

- `h[0]` multiplies the newest sample. Initial state is zero.
- Products are exact Q2.30 integers. No product or partial sum is rounded or saturated.
- One rounding step follows accumulation: nearest, ties away from zero.
- Saturation to [-32768, 32767] follows rounding.
- The full convolution has `N+M-1` outputs. A streaming filter obtains the last `M-1` by accepting `M-1` zeros. Without them its output is the first `N` samples of the same sequence.
- -32768 is a valid input and coefficient. `(-32768)*(-32768) = 2^30` is exact and yields 32767 after saturation.

## Rounding profiles

`floor` below is an arithmetic right shift. The integer forms are exact for every accumulator that has headroom for the added constant.

| Profile | Integer form | -0.5 / +0.5 LSB | Used by |
| --- | --- | --- | --- |
| `half_away` | `(acc + 16384 - (acc < 0)) >> 15` | -1 / 1 | contract, C, C++ |
| `half_even` | `(acc + 16384) >> 15`, minus 1 if tie and result odd | 0 / 0 | SDR course Python exercise |
| `half_up` | `(acc + 16384) >> 15` | 0 / 1 | SDR course RTL |
| `floor` | `acc >> 15` | -1 / 0 | CMSIS-DSP `arm_fir_q15` |

The nearest profiles differ only when the low 15 bits of `acc` equal 16384. Rounding rules that differ before saturation can still agree after it.

## Accumulator width

One product lies in [-32768·32767, 2^30]. For `M` taps the largest sum is `M·2^30` and the most negative is `-M·(2^30 - 2^15)`. The positive end governs. A signed width `W` must satisfy `M·2^30 <= 2^(W-1) - 1`, hence

```text
W_min = 32 + floor(log2 M)
```

| Taps | Largest sum | W_min | `32 + ceil(log2 M)` |
| ---: | --- | ---: | ---: |
| 4 | 2^32 | 34 | 34 |
| 9 | 9·2^30 | 35 | 36 |
| 31 | 31·2^30 | 36 | 37 |
| 63 | 63·2^30 | 37 | 38 |
| 127 | 127·2^30 | 38 | 39 |

The common estimate in the last column treats each product as a full 32-bit number. A product has magnitude at most 2^30, so that estimate wastes one bit unless `M` is a power of two.

The rounding constant needs no extra bit: `M·2^30 + 2^14 <= 2^(W-1) - 1` also holds for every integer `M >= 1`, because the gap to `2^(W-1)` is at least 2^30.

For fixed coefficients the bound is `2^15 · sum|h[k]|`. The width can then be smaller. For arbitrary taps `W_min` is also necessary: all taps and samples equal to -32768 reach the maximum.

Two's-complement wraparound of a partial sum is harmless if the final sum fits in `W` bits, because addition is modular. This applies to RTL and to unsigned arithmetic. Signed overflow in C is undefined, so the C kernels use `int64_t`, which holds 65,536 taps (2^46) with a wide margin.

## Error terms

These terms are evaluated separately:

| Term | Definition | Bound |
| --- | --- | --- |
| Input quantization | `sum(h·(x_q - x))` | `2^-16 · sum\|h\|` |
| Coefficient quantization | `sum((h_q - h)·x_q)` | `2^-16 · sum\|x_q\|` |
| Output rounding | `round(acc/2^15) - acc/2^15` | 1/2 LSB nearest; below 1 LSB floor |
| Saturation | `sat16(r) - r`, `r` is the rounded integer | unbounded; reported as counts per side |
| Implementation | `y_actual - y_contract` | 0 LSB required |

An output of 32767 or -32768 alone is not saturation. For exact values, nearest rounding clips upwards from 32767.5 LSB and floor from 32768. Downwards, half_away clips from -32768.5, half_even and half_up below it, and floor below -32768.

The first two bounds assume nearest quantization without clipping, for quantities scaled to [-1, 1). A bit-exact pass concerns only the last row. It does not show that Q15 is accurate enough for an application.

## float32 profile

Input and taps are the same integers divided by 2^15, which is exact in binary32. The reference is `acc / 2^30`, exact in binary64 because `|acc| < 2^53`. The acceptance bound for each output is

```text
|y32 - ref| <= gamma_M * sum|h[k]·x[n-k]|,   gamma_M = M·u / (1 - M·u),  u = 2^-24
```

This is the standard forward bound for `M` rounded products and their sum in any order. FMA contraction only removes roundings. The bound scales with the data, unlike a fixed 1e-6. No clipping applies. Bitwise equality between float kernels is not required.

## CMSIS-DSP profile

Version 1.16.2, commit `d5717e454fec0337bef114a21f1d2d01d74f2701`. Properties read from the source and checked by this experiment:

- `arm_fir_q15` accumulates in 64 bits, discards 15 bits and saturates. This is the `floor` profile.
- Coefficients are stored in time-reversed order.
- The documentation requires an even tap count of at least four. With DSP instructions, `arm_fir_init_q15` rejects an odd count. A 31-tap filter must be padded with a zero for the oldest sample, the first element of the reversed array, and runs as 32 taps.
- Without `ARM_MATH_DSP`, init accepts an odd count, but the processing loop handles `numTaps >> 1` pairs. The last stored coefficient, `h[0]`, is then never applied. The experiment always pads and tests this behavior separately.

CMSIS Q15 is compared with the `floor` column, never with a tolerance against the reference contract.
