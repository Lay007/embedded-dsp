# Experiment 001: FIR float32

[Русский](README_RU.md) · [Results](results/README.md)

Compare a portable C FIR with CMSIS-DSP on identical frozen inputs. Check numerical correctness and block state before comparing kernel cycle counts. No external modules, ADC, DMA or audio interface are involved.

## Frozen contract

| Parameter | Value |
| --- | --- |
| Equation | `y[n] = sum(b[k] * x[n-k], k=0..T-1)`; `x[n]=0` for negative n |
| Main filter | 31-tap low-pass, Hamming-windowed sinc, DC-normalized before binary32 rounding |
| Model sample rate / design cutoff | 48,000 samples/s / 6,000 Hz |
| Numeric format | Binary32 input, coefficients, state and accumulation |
| Reference | Independent Python direct convolution, binary64 products and `math.fsum` |
| Sample comparison | `abs(actual-reference) <= 2e-6 + 2e-5*abs(reference)`; all values finite |
| Coefficient convention | Portable API uses `b[0]` for the newest sample; CMSIS adapter reverses the array |
| State | Zero at each case/schedule start; preserved between blocks; no allocation |
| Block schedules | 1, 16, 64, 128; mixed 1/7/31/2/64/3/128, with a shortened final block |
| Fixtures | Zero, impulse, step, two tones, seeded noise, boundary impulses, asymmetric five-tap impulse |
| Tail | Append T-1 zero inputs to observe the complete FIR response |

The tolerance was fixed in the generator/header before the first implementation comparison. It applies to the frozen inputs, not arbitrary signal amplitudes. Bitwise equality between C and CMSIS is not required. For a given implementation, changing the block partition must leave outputs bitwise identical. The 48 kHz rate is a model parameter, not an operating sampler.

The [fixtures](../../tests/vectors/001_fir/README.md) record generation, seed, checksums and versions. [Portable API](../../algorithms/fir/README.md).

## Host reproduction

Use Linux or WSL with Python 3.12+, GCC, CMake 3.20+ and Ninja. Python's standard library generates and checks fixtures. The first CMake configuration downloads the pinned CMSIS-DSP v1.16.2 archive and verifies SHA-256. No MATLAB or NumPy dependency is required.

Run from the repository root in a Linux/WSL shell:

```bash
python3 experiments/001_fir/scripts/generate_vectors.py --verify
python3 -m unittest discover -s experiments/001_fir/scripts -v
cmake -S experiments/001_fir -B experiments/001_fir/build/host -G Ninja -DEXP001_SANITIZE=ON
cmake --build experiments/001_fir/build/host
mkdir -p experiments/001_fir/captures/host
ASAN_OPTIONS=detect_leaks=1 experiments/001_fir/build/host/exp001_fir > experiments/001_fir/captures/host/uart.ndjson
python3 experiments/001_fir/scripts/analyze.py --input experiments/001_fir/captures/host/uart.ndjson --output experiments/001_fir/captures/host --elf experiments/001_fir/build/host/exp001_fir
```

`--verify` checks frozen files and the generator hash without changing data. Running the generator without that option overwrites fixtures; do so only for an intentional experiment revision. Trigonometric regeneration can vary with Python/libm, so distribute and compare the frozen files.

## Target build

The build reuses Experiment 000's startup, linker, clock/UART adapter, DWT access and pinned CMSIS-Core/device sources without editing its firmware. This explicit dependency keeps both experiments on the validated board setup. CMSIS FIR is compiled separately with loop unrolling enabled.

From the repository root in PowerShell:

```powershell
$bundles = "$env:LOCALAPPDATA/stm32cube/bundles"
$env:Path = "$bundles/gnu-tools-for-stm32/15.3.1+st.1/bin;$bundles/ninja/1.13.2+st.1/bin;$env:Path"
cmake -S experiments/001_fir -B experiments/001_fir/build/target-216 -G Ninja -DEXP001_TARGET=ON -DEXP001_CLOCK_MHZ=216
cmake --build experiments/001_fir/build/target-216
cmake -S experiments/001_fir -B experiments/001_fir/build/target-16 -G Ninja -DEXP001_TARGET=ON -DEXP001_CLOCK_MHZ=16
cmake --build experiments/001_fir/build/target-16
arm-none-eabi-size experiments/001_fir/build/target-216/exp001_fir.elf
```

For offline reuse, pass the three `FETCHCONTENT_SOURCE_DIR_CMSIS_CORE`, `FETCHCONTENT_SOURCE_DIR_CMSIS_DSP` and `FETCHCONTENT_SOURCE_DIR_STM32F7_DEVICE` directories described in the [bring-up guide](../000_bringup/README.md). Host builds need only CMSIS-DSP. A target ELF is not evidence of target execution.

## Hardware run and timing

Obtain approval before changing target Flash. Use the verified Under Reset / hardware reset / 950 kHz path from Experiment 000. Keep external modules disconnected. This firmware leaves PA0 and MCO unconfigured; observations of the previous PWM do not apply after replacing it.

The UART is 115200 8N1 through ST-LINK. After a three-second delay the firmware emits a complete JSON-lines frame, then repeats. It sends every output as binary32 hex, so the host checks actual results against the independent oracle. The analyzer rejects missing/duplicate checks, nonfinite values, bad guards, wrong fixture hashes, incomplete frames and unexpected clock/cache/FPU settings. Leading fragments from joining an active stream are retained but excluded from the selected complete frame.

```powershell
python -m pip install -r experiments/001_fir/requirements.txt
python experiments/001_fir/scripts/analyze.py --port COMx --output experiments/001_fir/captures/target-216 --elf experiments/001_fir/build/target-216/exp001_fir.elf
python tools/check_docs.py
```

Replace COMx with the actual ST-LINK VCP port. Evidence folders contain raw UART, independently recomputed errors/statistics and hashes of sources, fixtures and executable. Never include ST-LINK serial numbers or private Flash backups.

Timing uses 31 taps and repeated blocks of seeded noise at B=16/64/128: eight warm-up calls and 101 measured calls per implementation and block size. State evolves continuously within a timing set. Inputs and outputs are in RAM, coefficients/code in Flash, FPU enabled, I/D caches disabled, SysTick interrupts enabled. Both implementations use `-O2 -ffp-contract=off -fno-fast-math -fno-lto`. CMSIS uses `ARM_MATH_LOOPUNROLL`; host uses its scalar host path, not ARM instructions.

DWT intervals include the call, state maintenance, barriers and counter overhead. UART, initialization and output consumption are outside the interval. An empty call is measured separately without subtraction. Unsigned subtraction handles one counter wrap; intervals must stay below 2^32 cycles. Report raw counts and min/median/p95/p99/max using nearest-rank percentiles. Time and utilization use nominal CPU frequency. They are estimates for kernel-only work; no streaming deadline or hard WCET claim is made. Static memory includes the fixture/test harness; stack high-water is not measured.

## Troubleshooting

- Numerical failure: retain the raw frame; check fixture hash, coefficient reversal, initial history and final partial block before changing tolerances.
- No complete UART frame: close other port users, resume/reset the MCU and allow up to 180 seconds for capture. Failed live captures are retained.
- Wrong firmware/profile: compare the frame's compiler, fixture hash and decoded register settings with the ELF being tested.
- CMake dependency failure: use a fresh build directory and verified local source archives. Do not mix host and target caches.

The [results report](results/README.md) distinguishes HOST, build-only and TARGET evidence.
