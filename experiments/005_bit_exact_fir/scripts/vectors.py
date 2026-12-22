"""Lock, verify and independently recompute the shared FIR profile vectors."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
SNAPSHOT = ROOT / "tests/vectors/005_bit_exact_fir"
SOURCE = "verification/vectors/fir_q15_profiles"
COLUMNS = ["n", "tap", "x", "acc", "half_away", "half_even", "half_up", "floor"]


def sat16(value):
    return max(-32768, min(32767, value))


# Shift-only forms, unlike the exact-fraction definitions in the generator.
UNCLIPPED = {
    "half_away": lambda a: (a + 16384 - (a < 0)) >> 15,
    "half_even": lambda a: ((a + 16384) >> 15) - ((a & 0xFFFF) == 0x4000),
    "half_up": lambda a: (a + 16384) >> 15,
    "floor": lambda a: a >> 15,
}
ROUND = {name: lambda a, rule=rule: sat16(rule(a)) for name, rule in UNCLIPPED.items()}


def convolve(taps, x):
    """Transposed FIR over Python integers; the generator uses the direct form."""
    state, result = [0] * len(taps), []
    for sample in x:
        state = [s + h * sample for s, h in zip(state[1:] + [0], taps)]
        result.append(state[0])
    return result


def load(directory=SNAPSHOT):
    """Return the manifest and {name: columns}, with taps and samples as integers."""
    manifest = json.loads((directory / "manifest.json").read_bytes())
    cases = {}
    for entry in manifest["cases"]:
        with (directory / f"{entry['name']}.csv").open(encoding="ascii", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != COLUMNS:
                raise ValueError(f"{entry['name']}: unexpected columns")
            rows = list(reader)
        case = {c: [int(r[c]) for r in rows if r[c] != ""] for c in COLUMNS}
        case["taps"] = case.pop("tap")
        cases[entry["name"]] = case
    return manifest, cases


def verify(directory=SNAPSHOT):
    manifest, cases = load(directory)
    outputs = 0
    for entry in manifest["cases"]:
        name, case = entry["name"], cases[entry["name"]]
        if hashlib.sha256((directory / f"{name}.csv").read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError(f"{name}: manifest checksum mismatch")
        if (len(case["taps"]), len(case["x"])) != (entry["taps"], entry["outputs"]):
            raise ValueError(f"{name}: size mismatch")
        if case["n"] != list(range(len(case["x"]))) or any(case["x"][entry["inputs"]:]):
            raise ValueError(f"{name}: malformed index or tail")
        acc = convolve(case["taps"], case["x"])
        if acc != case["acc"]:
            raise ValueError(f"{name}: accumulator mismatch")
        for profile, function in ROUND.items():
            if [function(a) for a in acc] != case[profile]:
                raise ValueError(f"{name}: {profile} mismatch")
        outputs += len(acc)
    return len(cases), outputs


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(directory=SNAPSHOT):
    lock = json.loads((directory / "vectors.lock.json").read_text(encoding="ascii"))
    present = {p.name for p in directory.iterdir() if p.suffix == ".csv"} | {"manifest.json"}
    if present != set(lock["sha256"]):
        raise ValueError(f"file set differs from lock: {sorted(present ^ set(lock['sha256']))}")
    for name, expected in lock["sha256"].items():
        if digest(directory / name) != expected:
            raise ValueError(f"{name}: differs from lock")
    return lock


def sync(source, directory=SNAPSHOT):
    def git(*command):
        return subprocess.check_output(["git", "-C", str(source), *command], text=True).strip()

    # A commit identifies the files only if the source directory is clean.
    if git("status", "--porcelain", "--", SOURCE, "tools/generate_fir_vectors.py",
           "tools/generate_fir_profile_vectors.py"):
        raise ValueError("source vectors or generators have uncommitted changes")
    names = sorted(p.name for p in (source / SOURCE).iterdir() if p.name != "README.md")
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.csv"):
        old.unlink()
    for name in names:
        (directory / name).write_bytes((source / SOURCE / name).read_bytes())
    manifest = json.loads((directory / "manifest.json").read_bytes())
    lock = {"repository": "https://github.com/Lay007/cpp-dsp-showcase",
            "commit": git("log", "-1", "--format=%H", "--", SOURCE), "path": SOURCE,
            "generator_version": manifest["generator_version"],
            "sha256": {name: digest(directory / name) for name in names}}
    (directory / "vectors.lock.json").write_bytes((json.dumps(lock, indent=1) + "\n").encode("ascii"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=SNAPSHOT)
    parser.add_argument("--source", type=Path, help="cpp-dsp-showcase checkout to compare byte for byte")
    parser.add_argument("--sync", action="store_true", help="replace the snapshot from --source")
    args = parser.parse_args()
    if args.sync:
        if not args.source:
            parser.error("--sync needs --source")
        sync(args.source, args.directory)
    lock = check(args.directory)
    if args.source:
        for name, expected in lock["sha256"].items():
            if digest(args.source / SOURCE / name) != expected:
                raise ValueError(f"{name}: source checkout differs from lock")
    count, outputs = verify(args.directory)
    print(f"Vectors PASS: {count} cases, {outputs} outputs, 4 profiles recomputed, "
          f"lock {lock['commit'][:12]}{', source identical' if args.source else ''}")


if __name__ == "__main__":
    main()
