"""Compare the timed interval and the kernels of two board images.

The question is whether a change of the measurement code can change the cycles.
Three levels are kept apart: identical bytes, the same operations with other
registers or addresses, and equal speed. A disassembly can show the first two.
Only a measurement on the board can show the third.
"""

import argparse
import json
from pathlib import Path
import re

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from elftools.elf.elffile import ELFFile

import analyze
import trace_m7

LINE = 32  # bytes of one Flash read line on the STM32F767
OTHERS = ("cycle_counter_read", "cycle_counter_elapsed", "c_f32", "cmsis_f32", "c_q15", "dual_q15", "cmsis_q15")


class Image:
    def __init__(self, path):
        with path.open("rb") as stream:
            elf = ELFFile(stream)
            self.symbols = trace_m7.Symbols(elf)
            self.segments = [(s["p_vaddr"], s.data()) for s in elf.iter_segments("PT_LOAD") if s["p_filesz"]]
            comment = elf.get_section_by_name(".comment")
            self.compiler = comment.data().split(b"\0")[0].decode() if comment else "unknown"

    def bytes(self, address, size):
        for start, data in self.segments:
            if start <= address and address + size <= start + len(data):
                return data[address - start:address - start + size]
        raise SystemExit(f"{address:#x} is outside the image")

    def code(self, address, size):
        decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
        return list(decoder.disasm(self.bytes(address, size), address))


def normalized(image, instructions):
    """Text without addresses: literals by content, branches by target, registers by first use."""
    names, result, start = {}, [], instructions[0].address
    for i in instructions:
        operands = i.op_str
        literal = re.search(r"\[pc, #(\w+)\]", operands)
        if literal:
            address = (i.address + 4 & ~3) + int(literal[1], 0)
            value = int.from_bytes(image.bytes(address, 4), "little")
            place = image.symbols.place(value)
            operands = operands.replace(literal[0], f"={place}")
        elif target := re.search(r"#(0x[0-9a-f]{7,8})$", operands):
            # A branch: another function by its name, a place in the same one by its distance.
            address = int(target[1], 0)
            inside = start <= address <= instructions[-1].address
            operands = operands.replace(target[0], f"{address - start:+}" if inside else image.symbols.owner(address))
        operands = re.sub(r"\b(r\d+|sb|sl|fp|ip)\b", lambda m: names.setdefault(m[0], f"R{len(names)}"), operands)
        result.append(f"{i.mnemonic} {operands}".strip())
    return result


def interval(image):
    """Instructions of measure() from the return of the first counter read to the second one."""
    code = image.code(*image.symbols.function("measure"))
    reads = [n for n, i in enumerate(code) if i.mnemonic == "bl" and
             image.symbols.owner(int(i.op_str.lstrip("#"), 0)) == trace_m7.READ]
    if len(reads) != 2:
        raise SystemExit(f"measure() calls the counter {len(reads)} times")
    return code[reads[0] + 1:reads[1] + 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--output", type=Path, help="write the comparison as JSON")
    args = parser.parse_args()
    images = [Image(args.old), Image(args.new)]
    if images[0].compiler != images[1].compiler:
        raise SystemExit("the images come from different compilers")
    timed = [interval(image) for image in images]
    texts = [normalized(image, code) for image, code in zip(images, timed)]
    report = {"compiler": images[0].compiler, "timed_interval": {
        "instructions": [len(code) for code in timed],
        "identical_bytes": bytes(b for i in timed[0] for b in i.bytes) == bytes(b for i in timed[1] for b in i.bytes),
        "same_operations_in_the_same_order": texts[0] == texts[1],
        "literal_loads_from_flash": [sum("[pc" in i.op_str for i in code) for code in timed],
        "stack_accesses": [sum("sp" in i.op_str for i in code) for code in timed],
        "start_modulo_32": [code[0].address % LINE for code in timed],
        "code": [[f"{i.mnemonic} {i.op_str}" for i in code] for code in timed]}, "functions": {}}
    for name in (*dict.fromkeys(analyze.KERNELS.values()), *OTHERS):
        places = [image.symbols.function(name) for image in images]
        code = [image.code(*place) for image, place in zip(images, places)]
        report["functions"][name] = {
            "identical_bytes": images[0].bytes(*places[0]) == images[1].bytes(*places[1]),
            "same_operations_in_the_same_order": normalized(images[0], code[0]) == normalized(images[1], code[1]),
            "start_modulo_32": [address % LINE for address, _ in places]}
    text = json.dumps(report, indent=1)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
