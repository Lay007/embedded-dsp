"""Observe which kernels an emulated benchmark really calls between its counter reads.

The firmware is not changed. Every call is observed at the kernel entry. A few
calls of each series are replayed instruction by instruction from a snapshot,
which shows the arithmetic and who stored the output. A call that is not in the
sample is only known to have entered the kernel and to have produced its output.
"""

import functools
import hashlib
import json

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                               UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_S0, UC_ARM_REG_SP)

import analyze

RAM, RAM_SIZE, CYCCNT = 0x20000000, 0x80000, 0xE0001004
READ = "cycle_counter_read"
ARGUMENTS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
REGISTERS = (*ARGUMENTS, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
             UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_CPSR,
             UC_ARM_REG_FPSCR, *range(UC_ARM_REG_S0, UC_ARM_REG_S0 + 32))
TWO_PRODUCTS = ("smlald", "smlsld", "smlad", "smlsd", "smuad", "smusd")
ONE_PRODUCT = ("mul", "mla", "mls", "smul", "smla", "smmul", "smmla", "smmls", "umul", "umla", "umaal",
               "vmul", "vmla", "vmls", "vnmul", "vnmla", "vnmls", "vfma", "vfms", "vfnma", "vfnms")


class CannotTrace(ValueError):
    """The image does not allow a reliable statement, so there is no evidence."""


def products(mnemonic):
    return 2 if mnemonic.startswith(TWO_PRODUCTS) else 1 if mnemonic.startswith(ONE_PRODUCT) else 0


def run_length(items):
    """[[count, item], ...] in the original order."""
    runs = []
    for item in items:
        if runs and runs[-1][1] == item:
            runs[-1][0] += 1
        else:
            runs.append([1, item])
    return runs


class Symbols:
    """Functions and objects of the ELF. An ambiguous or missing name raises CannotTrace."""

    def __init__(self, elf):
        table, source = elf.get_section_by_name(".symtab"), None
        if table is None:
            raise CannotTrace("the image has no symbol table")
        self.functions, self.objects = {}, {}
        for symbol in table.iter_symbols():
            kind = symbol["st_info"]["type"]
            if kind == "STT_FILE":
                source = symbol.name
            elif kind == "STT_FUNC" and symbol["st_shndx"] != "SHN_UNDEF":
                self.functions.setdefault(symbol.name, set()).add((symbol["st_value"], symbol["st_size"]))
            elif kind == "STT_OBJECT":
                # suite.c has its own static input, output and context.
                name = symbol.name
                if symbol["st_info"]["bind"] == "STB_LOCAL" and source != "main_target.c":
                    name = f"{source}:{name}"
                self.objects.setdefault(name, set()).add((symbol["st_value"], symbol["st_size"]))

    def function(self, name):
        """(address, size) of a function whose entry stands for every call of it."""
        found = self.functions.get(name, set())
        if len(found) != 1:
            raise CannotTrace(f"{len(found)} functions are named {name}")
        (value, size), = found
        if not value & 1 or not size:
            raise CannotTrace(f"{name} is not a sized Thumb function")
        # A clone made by the compiler would be called without passing the entry.
        clones = [n for n in self.functions if n.startswith(name + ".")]
        shared = [n for n, places in self.functions.items() if n != name and any(p[0] == value for p in places)]
        if clones or shared:
            raise CannotTrace(f"{name} is cloned or shares its code: {sorted(clones + shared)}")
        return value & ~1, size

    def object(self, name):
        found = self.objects.get(name, set())
        if len(found) != 1:
            raise CannotTrace(f"{len(found)} objects are named {name}")
        return next(iter(found))

    @functools.lru_cache(maxsize=None)
    def place(self, address):
        """Name an address by the object that contains it."""
        for name, places in self.objects.items():
            for start, size in places:
                if start <= address < start + size:
                    return name if address == start else f"{name}+{address - start}"
        return f"{address:#x}"

    def owner(self, address):
        for name, places in self.functions.items():
            if any(start & ~1 <= address < (start & ~1) + size for start, size in places):
                return name
        return f"{address:#x}"


class Tracer:
    """Hooks for one emulated run_benchmarks() call."""

    def __init__(self, machine, make_machine, elf, digest):
        self.uc, self.make_machine, self.digest = machine, make_machine, digest
        self.symbols = Symbols(elf)
        self.kernels = {name: self.symbols.function(name) for name in analyze.KERNELS.values()}
        self.read_entry, _ = self.symbols.function(READ)
        self.output, self.output_size = self.symbols.object("output")
        self.flash_taps = self.symbols.object("exp001_taps")
        for name in ("input", "context"):
            self.symbols.object(name)
        # Close to the wrap, so the firmware subtracts across it at least once.
        self.counter, self.reads, self.series, self.active = 2**32 - 5000, 0, 0, False
        self.snapshots = []
        self.reset()
        machine.hook_add(UC_HOOK_MEM_READ, self.on_read, begin=CYCCNT, end=CYCCNT + 3)
        machine.hook_add(UC_HOOK_CODE, self.on_read_entry, begin=self.read_entry, end=self.read_entry)
        for name, (address, _) in self.kernels.items():
            machine.hook_add(UC_HOOK_CODE, self.on_kernel, name, begin=address, end=address)

    def reset(self):
        self.tokens, self.elapsed, self.changes, self.arguments, self.pending = [], [], [], [], []
        self.open = False  # between an odd and the following even counter read
        # The image chooses the calls to replay, so its source cannot know them.
        seed = hashlib.sha256(f"{self.digest}/{self.series}".encode()).digest()
        first, last = analyze.WARMUP, analyze.WARMUP + analyze.REPETITIONS - 1
        inner = {first + 1 + int.from_bytes(seed[i:i + 4], "big") % (last - first - 1) for i in (0, 4)}
        self.chosen = {first, last} | inner

    def on_read(self, machine, access, address, size, value, user):
        # Steps of different length show which interval each reported time belongs to.
        self.reads += 1
        self.counter = (self.counter + 1 + self.reads * 2654435761 % 2**32 % 997) % 2**32
        machine.mem_write(CYCCNT, self.counter.to_bytes(4, "little"))
        if not self.active:
            return
        content = np.frombuffer(bytes(machine.mem_read(self.output, self.output_size)), dtype=np.uint8)
        if self.open:
            self.elapsed.append((self.counter - self.start[0]) % 2**32)
            different = np.flatnonzero(content != self.start[1])
            solid = len(different) and different[-1] - different[0] + 1 == len(different)
            self.changes.append([int(different[0]), int(different[-1]) + 1] if solid else
                                [] if not len(different) else ["scattered", len(different)])
            for snapshot in self.pending:
                if snapshot["result"] is None:
                    snapshot["result"] = content.tobytes()
        else:
            self.start = self.counter, content
        self.open = not self.open
        self.tokens.append("read")

    def on_read_entry(self, machine, address, size, user):
        if self.active and not self.open and len(self.elapsed) in self.chosen:
            self.pending.append({"call": len(self.elapsed), "result": None,
                                 "registers": [machine.reg_read(r) for r in REGISTERS],
                                 "ram": bytes(machine.mem_read(RAM, RAM_SIZE))})

    def on_kernel(self, machine, address, size, name):
        if self.active:
            self.tokens.append(name)
            context, source, target, count = (machine.reg_read(r) for r in ARGUMENTS)
            self.arguments.append([self.symbols.place(context).split("+")[0], self.symbols.place(source),
                                   self.symbols.place(target), count])

    def finish_series(self):
        """The trace record of the timing record that the firmware has just printed."""
        intervals, part, reads = [], [], 0
        for token in self.tokens:
            part.append(token)
            reads += token == "read"
            if reads == 2:
                intervals.append(part)
                part, reads = [], 0
        record = {"type": "trace", "intervals": run_length(intervals), "after_last_interval": part,
                  "arguments": run_length(self.arguments), "elapsed": self.elapsed[analyze.WARMUP:],
                  "output_changes": run_length(self.changes[analyze.WARMUP:]),
                  "sampled_calls": [self.replay(s) for s in self.pending]}
        self.series += 1
        self.reset()
        return record

    def replay(self, snapshot):
        """Repeat one interval with every instruction observed."""
        machine, counts, writers, taps = self.make_machine(), {}, {}, [0]
        machine.mem_write(RAM, snapshot["ram"])
        for register, value in zip(REGISTERS, snapshot["registers"]):
            machine.reg_write(register, value)
        entries, last = [0], [0]

        def on_code(uc, address, size, user):
            if address == self.read_entry:
                entries[0] += 1
                if entries[0] == 2:
                    uc.emu_stop()
                    return
            last[0] = address
            counts[address, size] = counts.get((address, size), 0) + 1

        def on_write(uc, access, address, size, value, user):
            for byte in range(address, address + size):
                writers[byte] = last[0]

        def on_taps(uc, access, address, size, value, user):
            taps[0] += 1

        machine.hook_add(UC_HOOK_CODE, on_code)
        machine.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=self.output, end=self.output + self.output_size - 1)
        machine.hook_add(UC_HOOK_MEM_READ, on_taps, begin=self.flash_taps[0], end=sum(self.flash_taps) - 1)
        machine.emu_start(self.read_entry | 1, 0xFFFFFFFE)
        content = bytes(machine.mem_read(self.output, self.output_size))
        if entries[0] != 2 or content != snapshot["result"]:
            raise CannotTrace(f"the replay of call {snapshot['call']} does not repeat the original")
        decoder, multiplies, total = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS), 0, 0
        for (address, size), count in counts.items():
            code = next(decoder.disasm(bytes(machine.mem_read(address, size)), address), None)
            if code is None:
                raise CannotTrace(f"cannot decode the instruction at {address:#x}")
            multiplies += count * (products(code.mnemonic) > 0)
            total += count * products(code.mnemonic)
        written = {}
        for address in writers.values():
            written[self.symbols.owner(address)] = written.get(self.symbols.owner(address), 0) + 1
        return {"call": snapshot["call"], "instructions": sum(counts.values()), "multiplies": multiplies,
                "products": total, "output_bytes_written_by": written, "reads_of_flash_taps": taps[0]}

    def line(self, text):
        """Return the text to add to the record after this line of the firmware."""
        try:
            kind = analyze.parse(text)["type"]
        except ValueError:
            return b""
        return (json.dumps(self.finish_series()) + "\n").encode() if self.active and kind == "timing" else b""

    def leftover(self):
        """Activity that no timing record explains must not be lost."""
        return (json.dumps(self.finish_series()) + "\n").encode() if self.tokens else b""
