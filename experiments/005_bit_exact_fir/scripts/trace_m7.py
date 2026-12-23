"""Observe which kernels an emulated benchmark really calls between its counter reads.

The firmware is not changed. Every call is observed at the kernel entry. Four calls
of each series are also observed instruction by instruction, which shows the
arithmetic and who stored the output. This happens in the one and only execution: it
is paused before such a call, observed, and paused again after it. An earlier version
repeated the call on a second machine and missed firmware that behaved differently
there. A call that is not in the sample is only known to have entered the kernel and
to have produced its output.
"""

import functools
import hashlib
import json

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3

import analyze

PPB, PPB_SIZE, CYCCNT = 0xE0000000, 0x100000, 0xE0001004
READ = "cycle_counter_read"
ARGUMENTS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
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


def choose(digest, series):
    """Four different measured calls: the first, the last and two between them.

    The hash of the image and the number of the series select the two, so the source
    of the image cannot know them. analyze.py derives the same calls in another way.
    """
    seed = hashlib.sha256(f"{digest}/{series}".encode()).digest()
    first, last = analyze.WARMUP, analyze.WARMUP + analyze.REPETITIONS - 1
    between = last - first - 1
    one = int.from_bytes(seed[:4], "big") % between
    two = int.from_bytes(seed[4:8], "big") % (between - 1)  # a place among the remaining calls
    return {first, last, first + 1 + one, first + 1 + two + (two >= one)}


class Observation:
    """What the instructions of one timed interval do."""

    def __init__(self, tracer, call):
        self.tracer, self.call, self.counts, self.writers, self.taps, self.last = tracer, call, {}, {}, 0, 0
        machine, output, taps = tracer.uc, (tracer.output, tracer.output_size), tracer.flash_taps
        self.hooks = [
            machine.hook_add(UC_HOOK_CODE, self.on_code),
            machine.hook_add(UC_HOOK_MEM_WRITE, self.on_write, begin=output[0], end=sum(output) - 1),
            machine.hook_add(UC_HOOK_MEM_READ, self.on_taps, begin=taps[0], end=sum(taps) - 1)]
        machine.ctl_flush_tb()  # code translated earlier would not call a new hook

    def on_code(self, machine, address, size, user):
        self.last = address
        self.counts[address, size] = self.counts.get((address, size), 0) + 1

    def on_write(self, machine, access, address, size, value, user):
        for byte in range(address, address + size):
            self.writers[byte] = self.last

    def on_taps(self, machine, access, address, size, value, user):
        self.taps += 1

    def finish(self):
        machine, symbols = self.tracer.uc, self.tracer.symbols
        for hook in self.hooks:
            machine.hook_del(hook)
        machine.ctl_flush_tb()
        decoder, multiplies, total = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS), 0, 0
        for (address, size), count in self.counts.items():
            code = next(decoder.disasm(bytes(machine.mem_read(address, size)), address), None)
            if code is None:
                raise CannotTrace(f"cannot decode the instruction at {address:#x}")
            multiplies += count * (products(code.mnemonic) > 0)
            total += count * products(code.mnemonic)
        written = {}
        for address in self.writers.values():
            written[symbols.owner(address)] = written.get(symbols.owner(address), 0) + 1
        return {"call": self.call, "instructions": sum(self.counts.values()), "multiplies": multiplies,
                "products": total, "output_bytes_written_by": written, "reads_of_flash_taps": self.taps}


class Tracer:
    """Hooks for one emulated run_benchmarks() call."""

    def __init__(self, machine, elf, digest):
        self.uc, self.digest = machine, digest
        self.symbols = Symbols(elf)
        self.kernels = {name: self.symbols.function(name) for name in analyze.KERNELS.values()}
        self.read_entry, _ = self.symbols.function(READ)
        self.output, self.output_size = self.symbols.object("output")
        self.flash_taps = self.symbols.object("exp001_taps")
        for name in ("input", "context"):
            self.symbols.object(name)
        # Close to the wrap, so the firmware subtracts across it at least once.
        self.counter, self.reads, self.series, self.active = 2**32 - 5000, 0, 0, False
        self.observation = self.switch = self.problem = None
        self.reset()
        machine.hook_add(UC_HOOK_MEM_READ, self.on_read, begin=CYCCNT, end=CYCCNT + 3)
        machine.hook_add(UC_HOOK_CODE, self.on_read_entry, begin=self.read_entry, end=self.read_entry)
        for name, (address, _) in self.kernels.items():
            machine.hook_add(UC_HOOK_CODE, self.on_kernel, name, begin=address, end=address)
        for begin, end in ((PPB, CYCCNT - 1), (CYCCNT + 4, PPB + PPB_SIZE - 1)):
            machine.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.on_peripheral, begin=begin, end=end)
        machine.hook_add(UC_HOOK_MEM_WRITE, self.on_peripheral, begin=CYCCNT, end=CYCCNT + 3)

    def reset(self):
        self.tokens, self.elapsed, self.changes, self.arguments, self.sampled = [], [], [], [], []
        self.open = False  # between an odd and the following even counter read
        self.chosen = choose(self.digest, self.series)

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
        else:
            self.start = self.counter, content
        self.open = not self.open
        self.tokens.append("read")

    def on_read_entry(self, machine, address, size, user):
        # This runs once more at the same address when the execution goes on.
        if not self.active or self.switch:
            return
        if self.observation and self.open or \
                not self.observation and not self.open and len(self.elapsed) in self.chosen - {s["call"] for s in self.sampled}:
            self.switch = True
            machine.emu_stop()

    def on_peripheral(self, machine, access, address, size, value, user):
        # Only the cycle counter is modelled. Anything else would steer the firmware
        # here by a value that the board does not have.
        if self.active and not self.problem:
            self.problem = f"the benchmark uses the register {address:#x}, which is not emulated"
            machine.emu_stop()

    def paused(self):
        """Called after each stop. True if the execution has to go on where it stopped."""
        if self.problem:
            raise CannotTrace(self.problem)
        if not self.switch:
            return False
        if self.observation:
            self.sampled.append(self.observation.finish())
            self.observation = None
        else:
            self.observation = Observation(self, len(self.elapsed))
        self.switch = None
        return True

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
        record = {"type": "trace", "series": self.series, "intervals": run_length(intervals), "after_last_interval": part,
                  "arguments": run_length(self.arguments), "elapsed": self.elapsed[analyze.WARMUP:],
                  "output_changes": run_length(self.changes[analyze.WARMUP:]),
                  "sampled_calls": self.sampled}
        self.series += 1
        self.reset()
        return record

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
