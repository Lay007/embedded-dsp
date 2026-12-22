# Portable FIR float32

[Русский](README_RU.md)

`fir_f32` implements direct-form FIR without hardware dependencies or dynamic allocation. See [Experiment 001](../../experiments/001_fir/README.md) for the equation, frozen vectors, host tests and target comparison.

Allocate T+B-1 float state samples, T coefficients in normal order and nonoverlapping input/output buffers. `fir_f32_init` clears history and stores the caller-owned pointers; keep those arrays alive. `fir_f32_process` accepts up to B samples, including a short final block. A zero-length call is a no-op. Reinitialize to reset history. Inputs/coefficients must be finite; overflow and NaN propagation are outside this experiment's contract. No clipping or saturation occurs.

Both functions return false on invalid scalar/pointer arguments. The caller is responsible for actual buffer lengths and nonoverlap. The source and public contract are in [fir_f32.h](fir_f32.h) and [fir_f32.c](fir_f32.c).

## Q15

`fir_q15` uses the same buffers and state rules for signed Q1.15. It accumulates in 64 bits, rounds once with ties away from zero and saturates. `fir_q15_process_dual` gives identical results with two products per instruction on cores with the Arm DSP extension. See the [numeric contract](../../experiments/005_bit_exact_fir/numeric_contract.md).
