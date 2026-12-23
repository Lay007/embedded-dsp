"""Start the regular capture step at the moment the operator presses RESET or restores the supply.

    python scripts/capture_on_event.py reset --image exp005 --port COMx
    python scripts/capture_on_event.py power-cycle --image exp005

The first frame after a start has the number 0. If the frame before was number 0 too,
only another frame 0 proves a RESET, and it begins 3 s after the button. This program
is faster than an operator who types a command. It sends nothing. It never decides
whether a reset took place: the bytes that the board sends afterwards do, and
session.py examines them as usual. The event that ends the wait may also be a lost
connection; the frame counter then goes on and the run is not counted as independent.

--approved is passed on to board_session.ps1 and has the same meaning there.
"""

import argparse
from pathlib import Path
import subprocess
import sys
import time

SCRIPTS = Path(__file__).resolve().parent
# Longest silence of a running board, measured: none inside a line, 1.2 s between two
# lines while it computes, 2.95 s between two frames.
IN_LINE, BETWEEN_LINES, BETWEEN_FRAMES = 0.4, 1.5, 3.6


class Watch:
    """Find the place where the stream of a running board breaks off."""

    def __init__(self):
        self.tail, self.last = b"", None

    def feed(self, now, data):
        """Return "reset", "unclear" or None."""
        if data:
            self.tail, self.last = (self.tail + data)[-4000:], now
            return None
        if self.last is None:
            return None  # a board that never sent anything cannot stop
        silence = now - self.last
        if not self.tail.endswith(b"\n"):
            return "reset" if silence > IN_LINE else None
        if self.tail.splitlines()[-1].startswith(b'{"type":"end"'):
            # The start may be anywhere in the pause, so frame 0 can come too early.
            return "unclear" if silence > BETWEEN_FRAMES else None
        return "reset" if silence > BETWEEN_LINES else None


def wait_for_reset(port, limit):
    import serial
    watch, end = Watch(), time.monotonic() + limit
    with serial.Serial(port, 115200, timeout=0.05) as stream:
        print("listening; press RESET once", flush=True)
        while time.monotonic() < end:
            found = watch.feed(time.monotonic(), stream.read(stream.in_waiting or 1))
            if found == "unclear":
                raise SystemExit("the board stopped between two frames; start again and press RESET once more")
            if found:
                return port
    raise SystemExit("no reset was seen")


def probe_port():
    from serial.tools import list_ports
    found = [p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x0483, 0x374B)]
    if len(found) > 1:
        raise SystemExit("more than one ST-LINK port; leave only the board of the experiment")
    return found[0] if found else None


def wait_for_power(limit, port=probe_port, sleep=time.sleep):
    end = time.monotonic() + limit
    if not port():
        raise SystemExit("no ST-LINK port at the start")
    print("waiting; disconnect the supply for ten seconds, then connect it again", flush=True)
    for present in (False, True):
        while bool(port()) != present:
            if time.monotonic() > end:
                raise SystemExit("the port did not return" if present else "the port did not disappear")
            sleep(0.2)
    sleep(1)  # the driver needs a moment before the port can be opened
    return port()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("event", choices=("reset", "power-cycle"))
    parser.add_argument("--image", choices=("exp001", "exp005"), required=True)
    parser.add_argument("--port", help="ST-LINK VCP; needed for reset")
    parser.add_argument("--seconds", type=float, default=540, help="give up after this time")
    parser.add_argument("--work", help="session directory, as for board_session.ps1")
    parser.add_argument("--approved", action="store_true", help="the session is approved")
    args = parser.parse_args()
    if not args.approved:
        parser.error("this starts a step that touches the board; add --approved after the approval")
    if args.event == "reset" and not args.port:
        parser.error("reset needs --port")
    port = wait_for_reset(args.port, args.seconds) if args.event == "reset" else wait_for_power(args.seconds)
    print(f"{args.event} seen, capture from {port}", flush=True)
    raise SystemExit(subprocess.call(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / "board_session.ps1"), "-Step", "capture",
         "-Image", args.image, "-Action", args.event, "-Port", port, "-Python", sys.executable, "-Approved",
         *(["-Work", args.work] if args.work else [])]))


if __name__ == "__main__":
    main()
