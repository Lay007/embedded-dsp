# Contributing

Use English for code, API documentation and issues. The Russian overview is supplementary.

- Describe the engineering question, expected behavior and acceptance criteria before implementation.
- Keep algorithm code independent of board peripherals; document units, scaling, state and buffer ownership.
- Include deterministic host tests, boundary cases and reference provenance for new kernels.
- Pin dependency revisions and record toolchain versions. Preserve third-party licenses.
- Label simulated, host-tested, target-tested and externally measured evidence separately.
- Record failures, limitations and raw measurement metadata; do not present estimates as measured results.
- Avoid committing proprietary SDKs, personal data, credentials or large generated artifacts.
- Use focused commits with meaningful messages. Explain why in comments; do not simply restate the code.

See [methodology](docs/methodology.md) for the experiment contract.
