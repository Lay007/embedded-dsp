"""Run board_session.ps1 against a simulated programmer, Flash and serial port.

No hardware is touched. The test copies the scripts into a temporary repository
with small images, and simulated tools keep the Flash in a file. It shows the
order of the steps and that each kind of failure stops the session. It cannot
show how the real programmer or board behave.
"""

import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

import session
import test_analyze
import vectors

# Windows PowerShell 5.1 and PowerShell 7 differ, so the test can select one of them.
SHELL = shutil.which(os.environ.get("EXP005_SHELL", "")) or shutil.which("powershell") or shutil.which("pwsh")
EXPERIMENT = "experiments/005_bit_exact_fir"

# Acts like STM32_Programmer_CLI as far as board_session.ps1 uses it. The file
# "fault" selects one defect.
PROGRAMMER = '''
import pathlib, struct, sys
here, a = pathlib.Path(__file__).parent, sys.argv[1:]
flash, fault = here / "flash.bin", (here / "fault").read_text() if (here / "fault").exists() else ""
(here / "calls").open("a").write(" ".join(a) + "\\n")
if fault == "exit code": sys.exit(1)
if fault == "message": print("Error: ST-LINK error (DEV_TARGET_NOT_HALTED)"); sys.exit(0)
if "-r32" in a: print("0xE000ED00 : " + ("410FC241" if fault == "cpu" else "411FC270"))
if "-u" in a:
    data = bytearray(flash.read_bytes())
    if fault == "second read" and a[-1].endswith("backup-2.bin"): data[77] ^= 1
    pathlib.Path(a[-1]).write_bytes(data[:1000] if fault == "short read" else data)
if "-w" in a:
    data, new = bytearray(flash.read_bytes()), pathlib.Path(a[a.index("-w") + 1]).read_bytes()
    if new[:4] == b"\\x7fELF":
        (offset, _, address, size), new = struct.unpack("<4I", new[56:72]), new
        data[address - 0x08000000:address - 0x08000000 + size] = new[offset:offset + size]
    else:
        data[:] = new
    if fault == "write": data[600] ^= 1
    flash.write_bytes(data)
    if fault == "power lost while writing": sys.exit(3)
'''

# Acts like "cmake --build": afterwards the image belongs to the sources.
CMAKE = '''
import pathlib, sys
here, a = pathlib.Path(__file__).parent, sys.argv[1:]
if (here / "fault").read_text() == "build" or a[0] != "--build": sys.exit(1)
(pathlib.Path(a[1]) / "exp005_fir.elf").write_bytes((here / "built").read_bytes())
'''

# The clock is simulated, so that a capture of several seconds takes no time.
CLOCK = '''
import pathlib, time
here = pathlib.Path(__file__).parent
clock = here / "clock"
now = [float(clock.read_text())]
def step(seconds):
    now[0] += seconds
    clock.write_text(repr(now[0]))
time.time = lambda: now[0]
time.monotonic = lambda: now[0]
time.step = step
'''

# A serial port that sends the file "uart" at the speed of the line.
SERIAL = '''
import pathlib
from time import step
here = pathlib.Path(__file__).parent
class SerialException(OSError): pass
class Serial:
    in_waiting = 1152
    def __init__(self, *_, **__): self.data = (here / "uart").open("rb")
    def __enter__(self): return self
    def __exit__(self, *_): self.data.close()
    def read(self, size):
        part = self.data.read(size)
        step(max(len(part), 1) / 11520)
        if not part and (here / "unplugged").exists(): raise SerialException("port vanished")
        if not part: step(0.5)
        return part
    def readline(self):
        line = self.data.readline()
        step(len(line) / 11520 + 0.5 * (not line))
        return line
'''

TRACE = '''
import sys
sys.path.insert(0, {scripts!r})
import test_analyze
open(sys.argv[2], "wb").write(test_analyze.benchmark_record())
'''


def image(content):
    """The smallest ELF with one segment at 0x08000200."""
    header = b"\x7fELF\x01\x01\x01" + bytes(9) + struct.pack("<HHIIIIIHHHHHH", 2, 40, 1, 0x08000201, 52, 0, 0, 52, 32, 1, 40, 0, 0)
    return header + struct.pack("<8I", 1, 84, 0x08000200, 0x08000200, len(content), len(content), 5, 4) + content


@unittest.skipUnless(SHELL and shutil.which("git"), "needs PowerShell and git")
class BoardSessionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name).resolve() / "repository"
        for item in (f"{EXPERIMENT}/scripts", "experiments/001_fir/scripts", "experiments/001_fir/results/target-216",
                     "tests/vectors/001_fir", "tests/vectors/005_bit_exact_fir", "algorithms/fir"):
            shutil.copytree(vectors.ROOT / item, cls.root / item, ignore=shutil.ignore_patterns("__pycache__"))
        (cls.root / "experiments/000_bringup/exp000_bringup").mkdir(parents=True)
        cls.images = {}
        for number, path in ((1, "001_fir/build/target-216/exp001_fir.elf"), (3, "003_dac_adc/build/target/exp003_dac_adc.elf"),
                             (5, "005_bit_exact_fir/build/target-216/exp005_fir.elf")):
            cls.images[number] = cls.root / "experiments" / path
            cls.images[number].parent.mkdir(parents=True)
            cls.images[number].write_bytes(image(bytes([number]) * 900))
        for number, path in ((1, "001_fir/results/target-216/manifest.json"), (3, "003_dac_adc/results/hardware/manifest.json")):
            path = cls.root / "experiments" / path
            path.parent.mkdir(parents=True, exist_ok=True)
            manifest = json.loads(path.read_bytes()) if path.exists() else {}
            path.write_text(json.dumps({**manifest, "executable_sha256": vectors.digest(cls.images[number])}))
        # Executing the image is tested elsewhere; this one holds no program.
        (cls.root / EXPERIMENT / "scripts/emulate_m7.py").write_text(
            TRACE.format(scripts=str(vectors.ROOT / EXPERIMENT / "scripts")))
        (cls.root / ".gitignore").write_text("build/\n__pycache__/\n")
        remote = cls.root.parent / "remote.git"
        for command in (["init", "-q", "--bare", str(remote)], ["init", "-q", str(cls.root)],
                        ["-C", str(cls.root), "add", "."],
                        ["-C", str(cls.root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "t"],
                        ["-C", str(cls.root), "remote", "add", "origin", str(remote)],
                        ["-C", str(cls.root), "push", "-q", "origin", "HEAD:main"]):
            subprocess.run(["git", "-c", "core.autocrlf=false", *command], check=True, capture_output=True)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.tools, self.work = Path(temporary.name).resolve() / "tools", Path(temporary.name).resolve() / "work"
        self.tools.mkdir()
        (self.tools / "programmer.py").write_text(PROGRAMMER)
        (self.tools / "cmake.py").write_text(CMAKE)
        (self.tools / "built").write_bytes(image(bytes([5]) * 900))
        (self.tools / "sitecustomize.py").write_text(CLOCK)
        (self.tools / "serial.py").write_text(SERIAL)
        (self.tools / "clock").write_text("1000000.0")
        flash = bytearray(b"\xff" * (2 << 20))
        flash[512:512 + 900] = bytes([3]) * 900
        flash[5000:5010] = b"other data"
        self.initial = bytes(flash)
        (self.tools / "flash.bin").write_bytes(flash)
        # With two PowerShell versions installed, 5.1 can find the module of 7 first. It
        # lists Get-FileHash as a cmdlet, but the library of 5.1 holds no such cmdlet.
        foreign = self.tools / "modules/Microsoft.PowerShell.Utility"
        foreign.mkdir(parents=True)
        (foreign / "Microsoft.PowerShell.Utility.psd1").write_text(
            "@{ModuleVersion='7.0.0.0'; PowerShellVersion='3.0'; NestedModules='Microsoft.PowerShell.Commands.Utility.dll'\n"
            "FunctionsToExport=@(); CmdletsToExport='Add-Member','ConvertFrom-Json','ConvertTo-Json','Get-Date','Get-FileHash',"
            "'New-Object','Select-Object','Sort-Object','Write-Host'}")
        self.programmer, self.cmake = self.command("programmer"), self.command("cmake")

    def command(self, name):
        if os.name == "nt":
            path = self.tools / f"{name}.cmd"
            path.write_text(f'@"{sys.executable}" "{self.tools / name}.py" %*\n@exit /b %ERRORLEVEL%\n')
        else:
            path = self.tools / name
            path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{path}.py" "$@"\n')
            path.chmod(0o755)
        return path

    def step(self, name, *options, stops=None, approved=True, fault=None):
        (self.tools / "fault").write_text(fault or "")
        environment = {**os.environ, "PYTHONPATH": str(self.tools), "PYTHONDONTWRITEBYTECODE": "1",
                       "USERPROFILE": str(self.work.parent), "LOCALAPPDATA": str(self.work.parent),
                       "PSModuleAnalysisCachePath": str(self.tools / "ModuleAnalysisCache")}
        if Path(SHELL).stem.lower() == "powershell":
            environment["PSModulePath"] = os.pathsep.join([str(self.tools / "modules"), os.environ.get("PSModulePath", "")])
        done = subprocess.run([SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                               str(self.root / EXPERIMENT / "scripts/board_session.ps1"), "-Step", name, "-Work", str(self.work),
                               "-Programmer", str(self.programmer), "-Python", sys.executable, "-CMake", str(self.cmake), *options,
                               *["-Approved"] * approved], capture_output=True, text=True, env=environment, timeout=120, cwd=self.tools)
        text = done.stdout + done.stderr
        self.assertEqual(done.returncode, 0 if stops is None else 1, text)
        self.assertIn(f"step {name}: done" if stops is None else f"STOPPED: {stops}", text)
        return text

    def calls(self):
        path = self.tools / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def board(self):
        return json.loads((self.work / "state.json").read_text(encoding="ascii"))["board"]

    def capture(self, action, factor=1, image="exp001", record=None, **options):
        """The operator acts, the board starts again and sends its first frame."""
        helper = test_analyze.SessionTest()
        helper.setUpClass()
        flags = session.PIN_RESET | (session.POWER_ON_RESET if action == "power-cycle" else 0)
        (self.tools / "uart").write_bytes(b"x\n" + (record or helper.frame(flags=flags, factor=factor)))
        clock = self.tools / "clock"
        clock.write_text(repr(float(clock.read_text()) + 20))
        return self.step("capture", "-Image", image, "-Action", action, "-Port", "COM0", **options)

    def prepare(self):
        self.step("check", approved=False)
        self.step("backup")
        self.step("program", "-Image", "exp001")

    def test_whole_session(self):
        self.prepare()
        for action in ("program", "reset", "power-cycle"):
            self.capture(action)
        self.assertIn("stage A: PASS, 3 runs", self.step("judge", approved=False))
        self.step("program", "-Image", "exp005")
        self.assertEqual(self.board(), "exp005")
        self.step("restore")
        self.assertEqual((self.tools / "flash.bin").read_bytes(), self.initial)
        (self.tools / "uart").write_bytes(b'x\n{"type":"ready","experiment":3,"setup":true}\n')
        self.step("ready", "-Port", "COM0")
        (self.tools / "uart").write_bytes(b'{"type":"ready","experiment":3,"setup":false}\n')
        self.step("ready", "-Port", "COM0", stops="")
        self.assertGreater(len((self.work / "session.log").read_text(encoding="utf-8-sig")), 1000)

    def test_nothing_reaches_the_board_without_approval_or_order(self):
        for name in ("backup", "program", "capture", "restore", "ready"):
            self.step(name, approved=False, stops=f"the step '{name}' touches the board")
        self.step("backup", stops="run the step \"check\" first")
        self.step("check", approved=False)
        self.step("check", approved=False, stops="")
        self.step("program", "-Image", "exp001", stops="run the step \"backup\" first")
        self.step("restore", stops="run the step \"backup\" first")
        self.assertEqual(self.calls(), [])

    def test_failures_of_the_backup_stop_the_session(self):
        self.step("check", approved=False)
        for fault, reason in (("exit code", "programmer"), ("message", "programmer"), ("cpu", "the CPU is not a Cortex-M7"),
                              ("short read", "the Flash dump"), ("second read", "the two Flash reads differ")):
            with self.subTest(fault):
                self.step("backup", fault=fault, stops=reason)
                for path in self.work.glob("backup-*.bin"):
                    path.unlink()
                self.step("program", "-Image", "exp001", stops="run the step \"backup\" first")
        self.assertFalse([c for c in self.calls() if "-w" in c.split()])
        # An unknown image on the board needs a decision.
        (self.tools / "flash.bin").write_bytes(b"\xff" * (2 << 20))
        self.step("backup", stops="")
        self.step("program", "-Image", "exp001", stops="run the step \"backup\" first")

    def test_failures_while_writing_leave_a_way_back(self):
        self.step("check", approved=False)
        self.step("backup")
        for fault in ("exit code", "message", "write", "power lost while writing"):
            with self.subTest(fault):
                self.assertIn("-Step restore", self.step("program", "-Image", "exp001", fault=fault, stops=""))
                self.assertEqual(self.board(), "unknown")
                self.capture("reset", stops="the board holds 'unknown'")
        self.step("restore", fault="write", stops="the restored Flash differs")
        self.step("restore")
        self.assertEqual((self.tools / "flash.bin").read_bytes(), self.initial)
        (self.work / "backup-1.bin").write_bytes(b"changed")
        self.step("restore", stops="backup-1.bin has changed")
        self.assertEqual((self.tools / "flash.bin").read_bytes(), self.initial)

    def test_only_a_passed_stage_a_leads_to_experiment_005(self):
        self.prepare()
        self.step("program", "-Image", "exp005", stops="stage A has no captures")
        self.capture("program")
        self.capture("reset", record=b'{"type":"begin"}\n', stops="")
        self.capture("reset")
        self.assertIn("not used: exp001-02", self.step("judge", approved=False, stops=""))
        self.capture("power-cycle", factor=1.02)
        self.assertIn("stage A: REPEAT", self.step("program", "-Image", "exp005", stops=""))
        self.assertEqual(self.board(), "exp001")
        self.capture("reset", factor=1.04)
        self.assertIn("stage A: STOP", self.step("program", "-Image", "exp005", stops=""))
        self.step("restore")

    def test_a_full_disk_stops_before_the_board_is_touched(self):
        full = "-MinimumFree", str(10**15)
        self.step("check", *full, approved=False, stops="less than")
        self.step("check", approved=False)
        self.step("backup", *full, stops="less than")
        self.step("backup")
        self.step("program", "-Image", "exp001", *full, stops="less than")
        self.assertFalse([c for c in self.calls() if "-w" in c.split()])

    def test_the_image_is_built_from_the_checked_commit(self):
        self.images[5].write_bytes(image(b"\7" * 900))
        self.step("check", approved=False, fault="build", stops="cmake")
        self.assertFalse((self.work / "state.json").exists())
        self.step("check", approved=False)
        state = json.loads((self.work / "state.json").read_text(encoding="ascii"))
        self.assertEqual(state["exp005"], vectors.digest(self.tools / "built"))

    def test_changed_sources_and_images_are_refused(self):
        kernel = self.root / "algorithms/fir/fir_q15.c"
        content = kernel.read_bytes()
        self.addCleanup(kernel.write_bytes, content)
        kernel.write_bytes(content + b"\n")
        self.step("check", approved=False, stops="the sources of the firmware have uncommitted changes")
        kernel.write_bytes(content)
        self.step("check", approved=False)
        self.step("backup")
        good = self.images[1].read_bytes()
        self.addCleanup(self.images[1].write_bytes, good)
        self.images[1].write_bytes(good + b"\0")
        self.step("program", "-Image", "exp001", stops="exp001 has changed since the check")
        self.assertEqual(self.board(), "exp003")


if __name__ == "__main__":
    unittest.main()
