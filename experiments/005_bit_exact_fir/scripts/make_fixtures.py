"""Translate the locked CSV vectors into a C table at build time."""

import argparse
import json
from pathlib import Path

import vectors


def array(kind, name, values, suffix=""):
    body = ",".join(f"{v}{suffix}" for v in values)
    return f"static const {kind} {name}[] = {{{body}}};\n"


def experiment_001():
    """Float taps and noise of the Experiment 001 benchmark, as exact literals."""
    path = vectors.ROOT / "tests/vectors/001_fir/vectors.json"
    noise = next(c for c in json.loads(path.read_bytes())["cases"] if c["name"] == "noise")
    taps = noise["coefficients"]
    if len(taps) != 31 or taps != taps[::-1]:
        raise SystemExit("Experiment 001 taps are not 31 symmetric values")
    return [f"const float {name}[] = {{{','.join(v.hex() + 'f' for v in values)}}};\n"
            for name, values in (("exp001_taps", taps), ("exp001_noise", noise["input"][:128]))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    vectors.check()
    _, cases = vectors.load()
    text = ['#include "fixtures.h"\n']
    rows = []
    for i, (name, c) in enumerate(cases.items()):
        # -32768 as an int16_t initializer is an ordinary int constant here.
        text += [array("int16_t", f"h{i}", c["taps"]), array("int16_t", f"x{i}", c["x"]),
                 array("int64_t", f"a{i}", c["acc"], "LL"),
                 array("int16_t", f"r{i}", c["half_away"]), array("int16_t", f"f{i}", c["floor"])]
        rows.append(f'    {{"{name}", {len(c["taps"])}, {len(c["x"])}, h{i}, x{i}, a{i}, r{i}, f{i}}},\n')
    sha = vectors.digest(vectors.SNAPSHOT / "manifest.json")
    text += experiment_001()
    text += ["const fir_fixture fixtures[] = {\n", *rows, "};\n",
             "const size_t fixture_count = sizeof(fixtures) / sizeof(fixtures[0]);\n",
             f'const char fixture_sha256[] = "{sha}";\n']
    args.output.write_text("".join(text), encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
