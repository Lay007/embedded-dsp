# Repository instructions

- Maintain project documentation in English and Russian. English is the primary edition. Keep both editions in sync in the same change and link them to each other.
- Follow the existing naming convention. Use `README.md` and `README_RU.md` for directory entry points, and `name.md` and `name_RU.md` for other guides and reports.
- Write code comments, issues, pull requests and commit messages in English.
- Run `python tools/check_docs.py` after editing documentation.
- Keep firmware build and parser testing commands in the Experiment 000 README. Record actual hardware evidence and keep ST-LINK serial numbers, private flash backups and machine-specific paths out of the repository.
- Obtain approval before changing target Flash, option bytes or ST-LINK firmware.
- Before implementing an experiment, document its plan in English and Russian: engineering question, hypothesis, fixed configuration, stimuli, procedure, acceptance criteria, required connections and evidence limits. Keep planned work distinct from measured results.

## Start and end of a work session

Assume that no earlier conversation is available. The documents hold the state; correct them when they disagree with the code or with measured data.

Before significant work:

1. Run `git status`, `git log -5` and `git fetch`. Compare the branch with its remote. Do not touch changes or stashes you did not make.
2. Read [experiment state](docs/roadmap.md#experiment-state) for the last finished stage, rejected explanations and open questions. Do not repeat finished measurements without a reason.
3. Read the README and plan of the experiment in question. For Experiment 005, start with its [status](experiments/005_bit_exact_fir/status.md).
4. Before touching the board, read [state of the lab board](platforms/stm32f767zi/README.md#state-of-the-lab-board).

After significant work, update in English and Russian: the status or results of the experiment, the experiment state in the roadmap, and the state of the lab board after every hardware session. Record the conclusion, its limits, open questions and one next step. Then run the checks and commit.

An approval written in a document covers only the steps that it names. A write to Flash outside them needs a new one.
