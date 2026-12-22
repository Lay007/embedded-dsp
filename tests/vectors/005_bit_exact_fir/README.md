# Experiment 005 vectors

[Русский](README_RU.md) · [Guide](../../../experiments/005_bit_exact_fir/README.md)

This directory is a byte-identical snapshot of `verification/vectors/fir_q15_profiles` in [cpp-dsp-showcase](https://github.com/Lay007/cpp-dsp-showcase). That repository owns the generator and column description. `vectors.lock.json` holds the source commit and SHA-256 of every file. Do not edit the CSV files here.

```sh
python experiments/005_bit_exact_fir/scripts/vectors.py
python experiments/005_bit_exact_fir/scripts/vectors.py --source ../cpp-dsp-showcase
```

The first command needs only this repository. The second also compares the snapshot with a source checkout.
