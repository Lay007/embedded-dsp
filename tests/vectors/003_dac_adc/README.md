# Experiment 003 DAC commands

[Русский](README_RU.md) · [Engineering plan](../../../experiments/003_dac_adc/plan.md)

[stimuli.json](stimuli.json) contains frozen integer DAC commands for the step, 1 kHz and two-tone cases. These are commanded source values, not ADC measurements or hardware reference outputs. [stimuli.h](stimuli.h) encodes the same tables for firmware.

[manifest.json](manifest.json) records the generator environment and hashes of the contract, existing FIR fixture, generator and generated data. There is no random seed. Python rounds to the nearest integer with ties to even. The DAC register is preloaded with element 0; firmware copies a rotation starting at element 1 into DMA memory.

From the repository root, run `python experiments/003_dac_adc/scripts/generate_stimuli.py --verify`. Regeneration without `--verify` is for intentional documented revisions only. The numerical oracle must use actual recorded ADC codes.
