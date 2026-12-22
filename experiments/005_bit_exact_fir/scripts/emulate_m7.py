"""Run the numeric checks of the target ELF on an emulated Cortex-M7.

Needs `pip install unicorn==2.1.4 pyelftools==0.33`. This executes the real Arm
instructions of the firmware image. It models no timing, caches or peripherals.
"""

import argparse
import json
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M7)

import vectors

FLASH, RAM, STOP = 0x08000000, 0x20000000, 0x08300000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
    uc.mem_map(FLASH, 0x400000)
    uc.mem_map(RAM, 0x80000)
    text = bytearray()
    with args.elf.open("rb") as stream:
        elf = ELFFile(stream)
        # Load at run addresses, which replaces the startup copy of .data.
        for segment in elf.iter_segments("PT_LOAD"):
            if segment["p_filesz"]:
                uc.mem_write(segment["p_vaddr"], segment.data())
        symbols = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}
    putchar = symbols["__io_putchar"] & ~1

    def on_putchar(machine, address, size, user):
        text.append(machine.reg_read(UC_ARM_REG_R0) & 0xFF)
        machine.reg_write(UC_ARM_REG_PC, machine.reg_read(UC_ARM_REG_LR))

    uc.hook_add(UC_HOOK_CODE, on_putchar, begin=putchar, end=putchar)
    uc.reg_write(UC_ARM_REG_C1_C0_2, 0xF << 20)
    uc.reg_write(UC_ARM_REG_FPEXC, 1 << 30)

    def call(name, argument=0):
        uc.reg_write(UC_ARM_REG_SP, symbols["_estack"])
        uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        uc.reg_write(UC_ARM_REG_R0, argument)
        uc.emu_start(symbols[name] | 1, STOP)
        return uc.reg_read(UC_ARM_REG_R0)

    passed = call("run_checks") & 0xFF
    compiler = "gcc (ELF " + vectors.digest(args.elf)[:12] + ")"
    begin = {"type": "begin", "experiment": 5, "protocol": 1, "platform": "unicorn-cortex-m7",
             "mode": "checks", "compiler": compiler,
             "fixture_sha256": vectors.digest(vectors.SNAPSHOT / "manifest.json")}
    end = {"type": "end", "pass": passed == 1}
    args.output.write_bytes((json.dumps(begin) + "\n").encode() + bytes(text) + (json.dumps(end) + "\n").encode())
    print(f"captured {len(text)} bytes, checks {'PASS' if passed == 1 else 'FAIL'}")


if __name__ == "__main__":
    main()
