"""Run the numeric checks and the benchmark of a target ELF on an emulated Cortex-M7.

Needs requirements.txt. This executes the real Arm instructions of the firmware
image. It models no timing, caches or peripherals: the cycle counter returns
synthetic numbers, so the timing records from here say nothing about speed. A
benchmark that uses another system register is refused. After
each timing record the emulator adds a trace record that states which kernel was
called between which counter reads.

The checks need an image built with EXP005_EMULATION=ON, because the emulated FPU
has no double precision. --benchmark-only skips them and accepts the unmodified
image that is programmed into the board.
"""

import argparse
import faulthandler
import json
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc, UcError
from unicorn.arm_const import (UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M7)

import analyze
import trace_m7
import vectors

FLASH, STOP, RAM = 0x08000000, 0x08300000, 0x20000000


def make_machine(elf):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
    uc.mem_map(FLASH, 0x400000)
    uc.mem_map(RAM, 0x80000)
    uc.mem_map(trace_m7.PPB, trace_m7.PPB_SIZE)
    # Load at run addresses, which replaces the startup copy of .data.
    for segment in elf.iter_segments("PT_LOAD"):
        if segment["p_filesz"]:
            uc.mem_write(segment["p_vaddr"], segment.data())
    uc.reg_write(UC_ARM_REG_C1_C0_2, 0xF << 20)
    uc.reg_write(UC_ARM_REG_FPEXC, 1 << 30)
    return uc


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("elf", type=Path)
    parser.add_argument("output", type=Path, help="NDJSON record; written even after a failure")
    parser.add_argument("--benchmark-only", action="store_true", help="skip the numeric checks")
    parser.add_argument("--seconds", type=float, default=300, help="kill the emulation after this time")
    args = parser.parse_args()
    digest = vectors.digest(args.elf)
    begin = {"type": "begin", "experiment": 5, "protocol": analyze.PROTOCOL, "platform": analyze.EMULATOR,
             "mode": "benchmark" if args.benchmark_only else "checks", "trace": analyze.TRACE,
             "compiler": f"gcc (ELF {digest[:12]})", "elf_sha256": digest,
             "fixture_sha256": vectors.digest(vectors.SNAPSHOT / "manifest.json")}
    begin = (json.dumps(begin) + "\n").encode()
    # A run that is killed leaves this, not the record of an earlier run.
    analyze.replace(args.output, begin)
    # The timer of Unicorn 2.1.4 stopped good runs early when the PC was busy.
    faulthandler.dump_traceback_later(args.seconds, exit=True)
    text, line_start, end, code, uc = bytearray(), 0, b"", 3, None
    try:
        with args.elf.open("rb") as stream:
            elf = ELFFile(stream)
            uc = make_machine(elf)
            tracer = trace_m7.Tracer(uc, elf, digest)
            putchar, _ = tracer.symbols.function("__io_putchar")
            stack = next(s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols() if s.name == "_estack")

            def on_putchar(machine, address, size, user):
                nonlocal line_start
                character = machine.reg_read(UC_ARM_REG_R0) & 0xFF
                text.append(character)
                if character == 0x0A:
                    text.extend(tracer.line(bytes(text[line_start:-1])))
                    line_start = len(text)
                machine.reg_write(UC_ARM_REG_PC, machine.reg_read(UC_ARM_REG_LR))

            uc.hook_add(UC_HOOK_CODE, on_putchar, begin=putchar, end=putchar)

            def call(name):
                entry, _ = tracer.symbols.function(name)
                tracer.active = name == "run_benchmarks"
                uc.reg_write(UC_ARM_REG_SP, stack)
                uc.reg_write(UC_ARM_REG_LR, STOP | 1)
                uc.emu_start(entry | 1, STOP)
                while tracer.paused():
                    uc.emu_start(uc.reg_read(UC_ARM_REG_PC) | 1, STOP)
                if uc.reg_read(UC_ARM_REG_PC) & ~1 != STOP:
                    raise RuntimeError(f"{name} did not return")
                # AAPCS returns bool in the low byte.
                return uc.reg_read(UC_ARM_REG_R0) & 0xFF == 1

            # Not short-circuited: a failed check should not hide the benchmark record.
            passed = all([args.benchmark_only or call("run_checks"), call("run_benchmarks")])
            text.extend(tracer.leftover())
        end, code = (json.dumps({"type": "end", "pass": passed}) + "\n").encode(), 0 if passed else 1
        print(f"captured {len(text)} bytes, {'PASS' if passed else 'FAIL'}")
    except (UcError, RuntimeError, trace_m7.CannotTrace) as error:
        place = f" at {uc.reg_read(UC_ARM_REG_PC):#010x}" if uc else ""
        print(f"INCOMPLETE{place}: {error}")
    # Without the end record the analyzer reports INCOMPLETE.
    analyze.replace(args.output, begin + bytes(text) + end)
    raise SystemExit(code)


if __name__ == "__main__":
    main()
