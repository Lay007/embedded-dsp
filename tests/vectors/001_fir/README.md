# Experiment 001 fixtures

[Русский](README_RU.md) · [Experiment contract](../../../experiments/001_fir/README.md)

[vectors.json](vectors.json) is the authoritative frozen input/reference set. [fixtures.h](fixtures.h) encodes the same values as exact C hexadecimal literals for the host and target. Binary32 UART words are represented as eight hexadecimal digits; binary serialization uses little-endian byte order. The oracle retains binary64 precision instead of rounding the expected output to float32.

[manifest.json](manifest.json) records generator Python/platform and SHA-256 of both files and [the generator](../../../experiments/001_fir/scripts/generate_vectors.py). Python's standard library is sufficient. Generation uses xorshift32 (13/17/5), seed `0x767001`, 512 primary samples and 30 trailing zeros for the 31-tap cases. The asymmetric five-tap case has 64 primary samples and four trailing zeros.

The impulse checks coefficient direction; the asymmetric case makes reversal observable even when the main low-pass coefficients are symmetric. Boundary impulses and mixed/short blocks exercise history transfer. Tests analytically check impulse/step convolution and recompute the frozen oracle. No fixed-point saturation claim is made.

Run `python experiments/001_fir/scripts/generate_vectors.py --verify` from the root to verify hashes. The host/target analyzer also checks the JSON fixture hash embedded in the executable. Do not regenerate fixtures to make a failed implementation pass.
