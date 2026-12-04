# Reproducible experiment methodology

[Русский](methodology_RU.md)

## Experiment contract

Write the experiment plan before implementation and target execution. State the engineering question, falsifiable hypothesis, fixed configuration, controlled variables, stimulus generation, required connections, acquisition sequence, acceptance criteria and retained artifacts. Identify what the setup cannot verify. Keep the plan alongside the experiment, link it from the directory README, and record intentional revisions rather than rewriting acceptance criteria after observing results.

Each experiment records its question, hypothesis, mathematical definition, units, sample rate, numeric representation, coefficient order, initial state, block size, input generation seed, fixture format and acceptance criteria. Freeze the reference and tolerances before comparing implementations.

Use independently generated reference vectors (MATLAB or Python/NumPy/SciPy); record version, seed, script, byte order, scaling and checksum. Cover impulse, DC, tones, noise, zero input, boundaries and saturation where applicable. Compare with absolute/relative tolerances or a specified bit-exact fixed-point contract.

## Evidence levels

| Level | Meaning |
| --- | --- |
| MODEL | Analytical or simulated result |
| HOST | Reproducible host build/test |
| TARGET | Executed on specified target hardware |
| EXTERNAL | Verified against an independent measurement instrument |

Evidence levels are not interchangeable; estimates must not be called measurements.

## Performance protocol

Record board revision, clock tree, measured or configured CPU frequency, compiler/version/flags, library version, code/data placement, cache and interrupt state, block size, channel count, repetitions and warm-up. Use DWT CYCCNT with documented wraparound and measurement overhead; prevent optimization from eliminating the kernel. For external timing use GPIO and a suitable instrument; document resolution and uncertainty.

Report cycles per sample per channel, block latency, min/median/p95/p99/max, repetition count, code size and RAM (including state and buffers). Measure stack separately if claimed. Distinguish kernel-only from end-to-end streaming results. Preserve raw observations; report failures as well as successful runs.

For block size B per channel, C channels, CPU frequency f_cpu, sample rate f_s and measured total processing cycles K per block:

- deadline = B / f_s;
- cycles per sample per channel = K / (B*C);
- estimated CPU utilization = K*f_s/(B*f_cpu).

Average utilization alone cannot establish real-time guarantees. Check worst observed processing time, interrupt interference, DMA ownership, buffering and dropped blocks; finite measurements do not prove a hard WCET bound.

## Report

Include configuration, exact source commit, reference provenance, raw data path, plots, numerical accuracy, timing, resource use, limitations, and reproduction commands. No hardware claims before target execution.
