# Contributing

[Русский](CONTRIBUTING_RU.md)

Maintain project documentation in English and Russian. English is the primary edition. Update both editions together and link them to each other. Use `README.md` and `README_RU.md` for directory entry points, and `name.md` and `name_RU.md` for other documents. Use English for code, code comments, issues, pull requests and commit messages.

Run `python tools/check_docs.py` to check language pairs and local links. See [CI coverage and reproduction](docs/ci.md) for workflow checks and the distinction between software builds and board execution.

- Describe the engineering question, expected behavior and acceptance criteria before implementation.
- Keep algorithm code independent of board peripherals; document units, scaling, state and buffer ownership.
- Include deterministic host tests, boundary cases and reference provenance for new kernels.
- Pin dependency revisions and record toolchain versions. Preserve third-party licenses.
- Label simulated, host-tested, target-tested and externally measured evidence separately.
- Record failures, limitations and raw measurement metadata; do not present estimates as measured results.
- Avoid committing proprietary SDKs, personal data, credentials or large generated artifacts.
- Use focused commits with meaningful messages. Explain why in comments; do not simply restate the code.

See [methodology](docs/methodology.md) for the experiment contract.
