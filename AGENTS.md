# Repository instructions

- Maintain project documentation in English and Russian. English is the primary edition. Keep both editions in sync in the same change and link them to each other.
- Follow the existing naming convention. Use `README.md` and `README_RU.md` for directory entry points, and `name.md` and `name_RU.md` for other guides and reports.
- Write code comments, issues, pull requests and commit messages in English.
- Run `python tools/check_docs.py` after editing documentation.
- Keep firmware build and parser testing commands in the Experiment 000 README. Record actual hardware evidence and keep ST-LINK serial numbers, private flash backups and machine-specific paths out of the repository.
- Obtain approval before changing target Flash, option bytes or ST-LINK firmware.
- Before implementing an experiment, document its plan in English and Russian: engineering question, hypothesis, fixed configuration, stimuli, procedure, acceptance criteria, required connections and evidence limits. Keep planned work distinct from measured results.
