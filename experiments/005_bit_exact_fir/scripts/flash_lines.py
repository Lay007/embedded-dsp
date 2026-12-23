"""Count how often one call of each kernel moves to another 32-byte line of the Flash.

With the Flash accelerator and the caches off, code is read in such lines. The count
comes from the emulator, which has no timing: it shows the path of the instructions,
not how many reads the bus really makes. One observed call of each series is
reported, the call that trace_m7.py observes first. Compare it with cycles that
were measured on the board with the same ELF.
"""

import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile

from unicorn import UC_HOOK_MEM_READ

import emulate_m7
import trace_m7

LINE, FLASH_END = 32, 0x08200000


class Lines(trace_m7.Observation):
    """The normal observation, plus the changes of the line for code and for data."""

    def __init__(self, tracer, call):
        super().__init__(tracer, call)
        self.code_line = self.data_line = None
        self.code = self.data = 0
        self.hooks.append(tracer.uc.hook_add(UC_HOOK_MEM_READ, self.on_flash, begin=emulate_m7.FLASH, end=FLASH_END - 1))

    def on_code(self, machine, address, size, user):
        super().on_code(machine, address, size, user)
        for line in (address // LINE, (address + size - 1) // LINE):
            self.code += line != self.code_line
            self.code_line = line

    def on_flash(self, machine, access, address, size, value, user):
        self.data += address // LINE != self.data_line
        self.data_line = address // LINE

    def finish(self):
        return {**super().finish(), "code_lines": self.code, "data_lines": self.data}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("elf", type=Path)
    args = parser.parse_args()
    trace_m7.Observation = Lines
    with tempfile.TemporaryDirectory() as directory:
        record = Path(directory) / "trace.ndjson"
        sys.argv = [sys.argv[0], str(args.elf), str(record), "--benchmark-only"]
        with contextlib.redirect_stdout(io.StringIO()) as said:
            try:
                emulate_m7.main()
            except SystemExit as end:
                if end.code:
                    raise SystemExit(said.getvalue() or end.code) from None
        records = [json.loads(line) for line in record.read_bytes().splitlines()]
    timing = None
    for item in records:
        if item["type"] == "timing":
            timing = item
        for call in item["sampled_calls"][:1] if item["type"] == "trace" else []:
            print(json.dumps({**{k: timing[k] for k in ("data", "implementation", "block")},
                              **{k: call[k] for k in ("instructions", "products", "code_lines", "data_lines")}}))


if __name__ == "__main__":
    main()
