"""Capture one board run and register it, so that later stages can check its origin.

A directory holds raw.ndjson (everything received), summary.json (verdict of the
analyzer) and session.json (when each frame arrived, which image, what the
operator did before, which number the capture has in its series).

Only the board can prove that it started again: its frame counter went back, or
its reset flags, which the firmware reads once after a start, differ. The clocks of
the PC support conclusions, which are reported apart from facts. Nobody sees the
hand on the button: the operator action stays a statement.
"""

import argparse
import functools
import hashlib
import json
from pathlib import Path
import re
import struct
import time
import uuid

import analyze
import vectors
from analyze import EvidenceError, IncompleteEvidence

RECORDED = vectors.ROOT / "experiments/001_fir/results/target-216"
ACTIONS = ("program", "reset", "power-cycle")
PIN_RESET, POWER_ON_RESET = 1 << 26, 1 << 27  # RCC_CSR of the STM32F767
FLASH = 0x08000000
PAUSE = 3.0  # both programs wait this long before each frame
CLOCKS_AGREE = 2.0  # seconds; a larger difference means a clock change or a restart of the PC
UART_BYTES_PER_SECOND = 115200 / 10
BEGIN_001 = {"experiment": int, "protocol": int, "platform": str, "sequence": int, "clock_ok": bool, "compiler": str,
             "fixture_sha256": str, **dict.fromkeys(analyze.REGISTERS, int), "backend_bytes": int,
             "benchmark_buffers_bytes": int}
FIELDS_001 = {"begin": BEGIN_001, "api": {"pass": bool}, "end": {"pass": bool},
              "check": {"implementation": str, "case": str, "block": int, "failures": int, "guards": bool, "output_hex": list},
              "timing": {"implementation": str, "block": int, "warmup": int, "sink": int, "cycles": list}}
# They hold factory calibration and status bits; Experiment 001 checks the rest of them.
VARIABLE_001 = {"sequence", "reset_flags", "rcc_cr", "pwr_csr1"}
# `started`, `finished` and the frames use the monotonic clock. On Windows it counts from
# the start of the system, also during sleep, and is the same in every process.
SESSION = {"schema": int, "capture_id": str, "series": str, "order": int, "experiment": int, "operator_action": str,
           "image_sha256": str, "flash_dump_sha256": str, "flash_matches_image": bool, "started": float, "finished": float,
           "calendar_started": float, "calendar_finished": float, "frames": list, "raw_sha256": str}


def matches_flash(image, dump):
    """True if the Flash dump holds every loaded byte of the ELF at its address."""
    elf, data = image.read_bytes(), dump.read_bytes()
    if elf[:6] != b"\x7fELF\x01\x01":
        raise EvidenceError(f"{image.name} is not a 32-bit little-endian ELF file")
    table, entry, entries = struct.unpack_from("<I10xHH", elf, 28)
    parts = []
    for number in range(entries):
        kind, offset, _, address, size = struct.unpack_from("<5I", elf, table + number * entry)
        if kind == 1 and size:  # PT_LOAD with contents
            parts.append((address - FLASH, elf[offset:offset + size]))
    return bool(parts) and all(start >= 0 and data[start:start + len(part)] == part for start, part in parts)


def content_001(frame):
    """What the unchanged image must repeat exactly: all but times, counters and status bits."""
    kept = []
    for record in frame:
        record = {k: v for k, v in record.items() if k != "cycles"}
        if record["type"] == "begin":
            record = {k: v for k, v in record.items() if k not in VARIABLE_001}
        if record.get("implementation") == "empty":
            record.pop("sink", None)  # what an earlier series left in the buffer
        kept.append(record)
    return kept


def analyze_001(raw, wanted=None):
    """Check every complete frame of an Experiment 001 capture; `wanted` is the recorded content."""
    lead, frames, tail = analyze.split_frames(raw)
    if any(r["type"] == "end" and r.get("pass") is not True for r in lead):
        raise EvidenceError("the capture starts inside a frame that reported failure")
    if not frames:
        raise IncompleteEvidence("no complete frame")
    series, first = [], frames[0][0]
    for number, frame in enumerate([*frames, *([tail[:1]] if tail else [])]):
        if not analyze.same(frame[0], {**first, "sequence": (first.get("sequence", 0) + number) % 2**32}):
            raise EvidenceError("the frames do not come from one uninterrupted run")
    for frame in frames:
        for record in frame:
            if record["type"] not in FIELDS_001:
                raise EvidenceError(f"unexpected record {record['type']}")
            analyze.strict(record, FIELDS_001[record["type"]])
        if frame[0]["reset_flags"] & ~analyze.RESET_FLAGS:
            raise EvidenceError("reset_flags holds bits that the firmware masks")
        try:
            result = analyze.experiment_001().analyze(b"".join(json.dumps(r).encode() + b"\n" for r in frame))
        except (ValueError, KeyError, TypeError) as error:
            raise EvidenceError(str(error)) from error
        if result["evidence_level"] != "TARGET" or first["core_hz"] != 216_000_000:
            raise EvidenceError("not a board record at 216 MHz")
        if wanted is not None and not analyze.same(content_001(frame), wanted):
            raise EvidenceError("outputs or configuration differ from the recorded Experiment 001 image")
        series.append([{"implementation": t["implementation"], "block": t["block"], "median": t["cycles"]["median"],
                        "min": t["cycles"]["min"], "max": t["cycles"]["max"]} for t in result["timings"]])
    return {"status": "PASS", "evidence_level": "TARGET", "configuration": first, "complete_frames": len(frames),
            "timings": series, "raw_sha256": hashlib.sha256(raw).hexdigest()}


@functools.lru_cache(maxsize=None)
def recorded_001():
    """The committed run, read again from its raw log."""
    raw = (RECORDED / "uart.ndjson").read_bytes()
    frames = analyze.split_frames(raw)[1]
    return analyze_001(raw), content_001(frames[0]), frames


def judge(experiment, attempt):
    if experiment == 5:
        return analyze.judge(attempt, source="port")
    return analyze.judge(attempt, examine_raw=lambda raw: analyze_001(raw, recorded_001()[1]))


def place(output, capture_id):
    """Series and number of a new capture. They give the order without any clock."""
    earlier = []
    for path in output.parent.glob("*/session.json"):
        try:
            other = json.loads(path.read_bytes())
            earlier.append((other["order"], other["series"]))
        except (ValueError, KeyError, TypeError):
            raise SystemExit(f"{path} is unreadable, so the order of the captures is unknown") from None
    order, series = max(earlier, default=(0, capture_id))
    return {"series": series, "order": order + 1}


def register(output, experiment, action, image, dump, obtain):
    """Store one capture. Nothing is overwritten, and no verdict exists before the end."""
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise SystemExit(f"{output} is not empty; choose a new directory")
    analyze.save_summary(output, {"status": "INCOMPLETE", "reason": "capture started, no verdict recorded",
                                  "raw_sha256": None})
    capture_id = uuid.uuid4().hex
    session = {"type": "session", "schema": 2, "capture_id": capture_id, **place(output, capture_id),
               "experiment": experiment, "operator_action": action,
               "image_sha256": vectors.digest(image), "flash_dump_sha256": vectors.digest(dump),
               "flash_matches_image": matches_flash(image, dump), "started": time.monotonic(), "calendar_started": time.time()}
    attempt = obtain()
    session.update(finished=time.monotonic(), calendar_finished=time.time(), frames=attempt.frames,
                   raw_sha256=hashlib.sha256(attempt.raw).hexdigest())
    analyze.replace(output / "raw.ndjson", attempt.raw)
    analyze.replace(output / "session.json", (json.dumps(session, indent=1) + "\n").encode())
    result = judge(experiment, attempt)
    if result["status"] == "PASS" and not session["flash_matches_image"]:
        result = {"status": "FAIL", "reason": "the Flash dump does not hold this image", "raw_sha256": session["raw_sha256"]}
    analyze.save_summary(output, result)
    return result


def load(directory, experiment, wanted=None):
    """Derive everything again from the raw log and compare it with the stored files."""
    try:
        session = json.loads((directory / "session.json").read_bytes(), object_pairs_hook=analyze.unique,
                             parse_constant=analyze.no_number)
        raw = (directory / "raw.ndjson").read_bytes()
        summary = json.loads((directory / "summary.json").read_bytes())
    except FileNotFoundError as error:
        raise IncompleteEvidence(f"{directory.name}: {Path(error.filename).name} is missing; "
                                 "only captures made by session.py are registered") from None
    except ValueError as error:
        raise EvidenceError(f"{directory.name}: unreadable: {error}") from None
    analyze.strict(session, SESSION)
    if session["type"] != "session":
        raise EvidenceError(f"{directory.name}: session.json is not a session")
    digest = hashlib.sha256(raw).hexdigest()
    if session["raw_sha256"] != digest or summary.get("raw_sha256") != digest:
        raise EvidenceError(f"{directory.name}: the stored files belong to different raw logs")
    if (session["schema"], session["experiment"]) != (2, experiment) or session["operator_action"] not in ACTIONS or \
            not re.fullmatch("[0-9a-f]{64}", session["capture_id"] + session["series"]) or not session["order"]:
        raise EvidenceError(f"{directory.name}: not a session of Experiment {experiment:03d}")
    if not session["flash_matches_image"]:
        raise EvidenceError(f"{directory.name}: the Flash was not confirmed to hold the image")
    result = analyze.verify(directory) if experiment == 5 else analyze_001(raw, wanted)
    if not analyze.same(summary, result):
        raise EvidenceError(f"{directory.name}: summary.json does not follow from raw.ndjson")
    check_arrival(directory, session, raw)
    return {"directory": directory, "session": session, "result": result, "raw": raw}


def check_arrival(directory, session, raw):
    """The noted frames have to be the frames of the log, at the speed of the serial line."""
    frames, marks = analyze.split_frames(raw)[1], session["frames"]
    previous = session["started"]
    sizes, offset, inside = [], 0, None
    for line in raw.splitlines(keepends=True):
        offset += len(line)
        try:
            kind = analyze.parse(line)["type"]
        except ValueError:
            continue
        if kind == "begin":
            inside = offset
        elif kind == "end" and inside is not None:
            sizes.append(offset - inside)
            inside = None
    if [type(m) is dict and m.get("bytes") for m in marks] != sizes or len(sizes) != len(frames):
        raise EvidenceError(f"{directory.name}: the arrival times do not describe this log")
    for mark, frame in zip(marks, frames):
        analyze.strict({"type": "frame", **mark}, {"sequence": int, "begin": float, "end": float, "bytes": int})
        if mark["sequence"] != frame[0]["sequence"] or not previous <= mark["begin"] <= mark["end"] <= session["finished"]:
            raise EvidenceError(f"{directory.name}: the arrival times do not describe this log")
        if mark["end"] - mark["begin"] < 0.9 * mark["bytes"] / UART_BYTES_PER_SECOND:
            raise EvidenceError(f"{directory.name}: a frame arrived faster than the serial line can send it")
        previous = mark["end"]


def relation(earlier, later):
    """Did the board start again between two captures? Return (proven, notes)."""
    notes = {"verified": [], "inferred": [], "explain": [], "problems": []}
    names = f"{earlier['directory'].name} and {later['directory'].name}"
    before, after = earlier["session"], later["session"]
    old, new = before["frames"][-1], after["frames"][0]
    flags = [r["result"]["configuration"]["reset_flags"] for r in (earlier, later)]
    proofs = []
    # At more than 3 s for each frame the counter cannot overflow; a value near its end is no evidence.
    if new["sequence"] <= old["sequence"] < 2**31:
        proofs.append(f"the frame counter went from {old['sequence']} to {new['sequence']}")
    if flags[0] != flags[1]:
        proofs.append("the reset flags differ")
    if proofs:
        notes["verified"].append(f"{names}: the board started again: {' and '.join(proofs)}")
    else:
        notes["explain"].append(f"{names}: nothing proves a reset in between, so they count as one run (frame counter {old['sequence']} "
                                f"to {new['sequence']}, same flags); reset the board and capture again")
    # The clock model. It explains and contradicts, but never proves a reset.
    gap = after["started"] - before["finished"]
    difference = after["calendar_started"] - before["calendar_finished"] - gap
    if abs(difference) > CLOCKS_AGREE:
        notes["explain"].append(f"{names}: the calendar moved {difference:+.0f} s against the monotonic clock (clock change or restart "
                                "of the PC), so the times support no conclusion")
        return bool(proofs), notes
    if gap < 0:
        notes["problems"].append(f"{names} overlap in time")
    period = old["end"] - old["begin"] + PAUSE
    # A running board sends one frame per period; after a start the counter begins at zero.
    surplus = (new["begin"] - old["begin"]) / period - (new["sequence"] - old["sequence"])
    if surplus < -0.5 or proofs and new["sequence"] * period > new["begin"] - old["end"] + 1:
        notes["problems"].append(f"{names}: the frame counter is higher than the time in between allows")
    elif not proofs and surplus > 0.5:
        notes["inferred"].append(f"{names}: about {surplus:.1f} frames fewer than a running board would have sent, a reset is likely")
    elif not proofs:
        notes["inferred"].append(f"{names}: the frame counter followed the clock, the board probably ran on, "
                                 f"although '{after['operator_action']}' was stated")
    return bool(proofs), notes


def independence(runs):
    """Return (number of runs with a proven start in between, notes) for captures in any order.

    Equal frames are no problem: SysTick and UART start after the PLL has locked
    and use the same clock, so the first frame after a reset may repeat exactly.
    """
    notes = {"verified": [], "inferred": [], "stated_by_operator": [], "explain": [], "problems": []}
    runs = sorted(runs, key=lambda r: r["session"]["order"])
    if len({r["session"]["capture_id"] for r in runs}) != len(runs):
        notes["problems"].append("the same capture was given twice")
    elif len({r["session"]["order"] for r in runs}) != len(runs) or len({r["session"]["series"] for r in runs}) != 1:
        notes["problems"].append("the captures do not form one series, their order is unknown")
    if len({r["session"]["image_sha256"] for r in runs}) != 1:
        notes["problems"].append("the runs used different images")
    independent, supply = 1, False
    for earlier, run in zip([None, *runs], runs):
        name, action = run["directory"].name, run["session"]["operator_action"]
        flags = run["result"]["configuration"]["reset_flags"]
        notes["stated_by_operator"].append(f"{name}: {action}")
        if flags & POWER_ON_RESET:
            notes["verified"].append(f"{name}: the reset flags show a power-on reset")
        elif action == "power-cycle":
            notes["explain"].append(f"{name}: a power cycle was stated, but the reset flags do not show it, so it does not count as one")
        if flags & POWER_ON_RESET and action != "power-cycle":
            notes["explain"].append(f"{name}: the supply was interrupted, although only '{action}' was stated")
        elif action != "power-cycle" and not flags & PIN_RESET:
            notes["explain"].append(f"{name}: '{action}' was stated, but the reset flags do not show the reset pin")
        if earlier:
            proven, more = relation(earlier, run)
            independent += proven
            supply |= proven and action == "power-cycle" and bool(flags & POWER_ON_RESET)
            for kind, texts in more.items():
                notes[kind] += texts
    if not supply:
        notes["problems"].append("no run after the first one follows a power cycle that the reset flags confirm")
    contents = [json.dumps(analyze.split_frames(r["raw"])[1][0]) for r in runs]
    if len(set(contents)) != len(contents):
        notes["explain"].append("two runs hold the same frame byte for byte; possible after a reset")
    return independent, notes


def wait_for_ready(port, seconds):
    """Listen for the ready record of the Experiment 003 image. Nothing is sent."""
    import serial
    deadline = time.monotonic() + seconds
    with serial.Serial(port, 115200, timeout=0.5) as stream:
        while time.monotonic() < deadline:
            try:
                record = analyze.parse(stream.readline())
            except ValueError:
                continue
            if record["type"] == "ready":
                return record.get("experiment") == 3 and record.get("setup") is True
    return False


def tell_relation(output, experiment):
    """Say at once whether this capture counts as another run; repeating it is cheap now."""
    wanted, runs = recorded_001()[1] if experiment == 1 else None, []
    for path in output.parent.glob("*/session.json"):
        try:
            runs.append(load(path.parent, experiment, wanted))
        except EvidenceError:
            continue  # another experiment or an unusable capture
    runs.sort(key=lambda r: r["session"]["order"])
    if len(runs) > 1:
        for kind, texts in relation(*runs[-2:])[1].items():
            for text in texts:
                print(f"  {kind}: {text}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("capture", help="record one frame of a running board and register it")
    capture.add_argument("--experiment", type=int, choices=(1, 5), required=True)
    capture.add_argument("--action", choices=ACTIONS, required=True, help="what the operator did just before this capture")
    capture.add_argument("--port", required=True, help="ST-LINK VCP")
    capture.add_argument("--image", type=Path, required=True, help="ELF that was programmed")
    capture.add_argument("--flash-dump", type=Path, required=True, help="Flash read back after programming")
    capture.add_argument("--seconds", type=float, default=300)
    capture.add_argument("--output", type=Path, required=True, help="new directory")
    compare = commands.add_parser("compare", help="check that a Flash dump holds an image")
    compare.add_argument("image", type=Path)
    compare.add_argument("dump", type=Path)
    ready = commands.add_parser("ready", help="wait for the start record of the Experiment 003 image")
    ready.add_argument("--port", required=True)
    ready.add_argument("--seconds", type=float, default=60)
    args = parser.parse_args()
    if args.command == "compare":
        same = matches_flash(args.image, args.dump)
        print("the dump holds the image" if same else "the dump does not hold the image")
        raise SystemExit(0 if same else 1)
    if args.command == "ready":
        good = wait_for_ready(args.port, args.seconds)
        print("Experiment 003 is ready" if good else "no valid ready record of Experiment 003")
        raise SystemExit(0 if good else 1)
    result = register(args.output, args.experiment, args.action, args.image, args.flash_dump,
                      lambda: analyze.capture(args.port, args.seconds))
    print(result["status"] + (f": {result['reason']}" if "reason" in result else f", {result['complete_frames']} frame"))
    if result["status"] == "PASS":
        tell_relation(args.output, args.experiment)
    raise SystemExit(analyze.EXIT_CODE[result["status"]])


if __name__ == "__main__":
    main()
