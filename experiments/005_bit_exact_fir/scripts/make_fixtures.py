"""Translate the locked CSV vectors into a C table at build time."""

import argparse
from pathlib import Path

import vectors


def array(kind, name, values, suffix=""):
    body = ",".join(f"{v}{suffix}" for v in values)
    return f"static const {kind} {name}[] = {{{body}}};\n"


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
    text += ["const fir_fixture fixtures[] = {\n", *rows, "};\n",
             "const size_t fixture_count = sizeof(fixtures) / sizeof(fixtures[0]);\n",
             f'const char fixture_sha256[] = "{sha}";\n']
    args.output.write_text("".join(text), encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
