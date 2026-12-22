"""Run the numeric checks of the target ELF on an emulated Cortex-M7.

Needs `pip install unicorn==2.1.4 pyelftools==0.33`. This executes the real Arm
instructions of the firmware image. It models no timing, caches or peripherals:
the cycle counter returns a running number, so timing records from here only show
that the benchmark code computes the right outputs.
"""

import argparse
import json
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import (UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_MODE_MCLASS, UC_MODE_THUMB,
                     Uc, UcError)
from unicorn.arm_const import (UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M7)

import analyze
import vectors

FLASH, RAM, STOP = 0x08000000, 0x20000000, 0x08300000
PPB, CYCCNT = 0xE0000000, 0xE0001004


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("elf", type=Path)
    parser.add_argument("output", type=Path, help="NDJSON record; written even after a failure")
    parser.add_argument("--seconds", type=float, default=300, help="limit for each call")
    args = parser.parse_args()
    # A failed start must not leave the record of an earlier run.
    args.output.unlink(missing_ok=True)
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
    uc.mem_map(FLASH, 0x400000)
    uc.mem_map(RAM, 0x80000)
    uc.mem_map(PPB, 0x100000)
    text, ticks = bytearray(), 0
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

    def on_cycle_read(machine, access, address, size, value, user):
        nonlocal ticks
        ticks += 1
        machine.mem_write(CYCCNT, ticks.to_bytes(4, "little"))

    uc.hook_add(UC_HOOK_CODE, on_putchar, begin=putchar, end=putchar)
    uc.hook_add(UC_HOOK_MEM_READ, on_cycle_read, begin=CYCCNT, end=CYCCNT + 3)
    uc.reg_write(UC_ARM_REG_C1_C0_2, 0xF << 20)
    uc.reg_write(UC_ARM_REG_FPEXC, 1 << 30)

    def call(name):
        uc.reg_write(UC_ARM_REG_SP, symbols["_estack"])
        uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        uc.emu_start(symbols[name] | 1, STOP, timeout=int(args.seconds * 1e6))
        if uc.reg_read(UC_ARM_REG_PC) & ~1 != STOP:
            raise TimeoutError(f"{name} did not return within {args.seconds:g} s")
        # AAPCS returns bool in the low byte.
        return uc.reg_read(UC_ARM_REG_R0) & 0xFF == 1

    compiler = "gcc (ELF " + vectors.digest(args.elf)[:12] + ")"
    begin = {"type": "begin", "experiment": 5, "protocol": analyze.PROTOCOL, "platform": "unicorn-cortex-m7",
             "mode": "checks", "compiler": compiler,
             "fixture_sha256": vectors.digest(vectors.SNAPSHOT / "manifest.json")}
    end, code = b"", 3
    try:
        # Not short-circuited: a failed check should not hide the benchmark record.
        passed = all([call("run_checks"), call("run_benchmarks")])
        end, code = (json.dumps({"type": "end", "pass": passed}) + "\n").encode(), 0 if passed else 1
        print(f"captured {len(text)} bytes, {'PASS' if passed else 'FAIL'}")
    except (UcError, TimeoutError) as error:
        print(f"INCOMPLETE at {uc.reg_read(UC_ARM_REG_PC):#010x}: {error}")
    # Without the end record the analyzer reports INCOMPLETE.
    analyze.replace(args.output, (json.dumps(begin) + "\n").encode() + bytes(text) + end)
    raise SystemExit(code)


if __name__ == "__main__":
    main()
