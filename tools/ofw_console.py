#!/usr/bin/env python3
"""Echo-verified Open Firmware console over telnet (Power Mac G5).

Move the G5's console to telnet at the ok prompt with
    " enet:telnet,<G5-IP>" io
then run:  python3 ofw_console.py session --host <G5-IP>

Safety model (details in README.md):
- A line is typed without Enter. Open Firmware's line editor draws its input
  buffer; the client renders that output like a terminal and presses Enter
  only when the input line shows exactly the intended text. On a mismatch,
  odd terminal output or timeout the line is erased with Ctrl-U and does not run.
- Scripts are linted before anything is sent: printable ASCII only, bounded
  line length, balanced definitions, and every line that executes a write,
  NVRAM, boot or console word needs an explicit "#! confirm" directive.
- Responses are checked against the shapes %probe recorded on the real
  firmware. Scripts and manual lines need that calibration.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import re
import selectors
import socket
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

VERSION = "0.1.0"
TOOLS_DIR = Path(__file__).resolve().parent
LOG_DIR = TOOLS_DIR / "logs"
DEFAULT_CALIBRATION = TOOLS_DIR / "ofw-calibration.json"
DEFAULT_SOCKET = LOG_DIR / "ofw.sock"

IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
OPT_ECHO, OPT_SGA = 1, 3
TELNET_CMD = {DONT: "DONT", DO: "DO", WONT: "WONT", WILL: "WILL"}

CTRL_U = b"\x15"
NEWLINES = {"cr": b"\r", "crlf": b"\r\n", "crnul": b"\r\x00"}
MAX_LINE = 70  # keeps the line editor from scrolling, which would change the echo

# Interpreter prompt "0 > " and compile-state prompt "0 ] " (both seen on this G5).
PROMPT_LINE_RE = re.compile(r"\A\d+ [>\]] \Z")
OK_RE = re.compile(r"\A(?P<out>.*?)[ \t]*\bok[ \t]*\n(?P<depth>\d+) > \Z", re.S)
# This firmware prints "ok" even after errors, but puts error messages on rows
# of their own; a clean line keeps its output on the input row.
OK_ONE_ROW_RE = re.compile(r"\A(?P<out>[^\n]*?)[ \t]*\bok[ \t]*\n(?P<depth>\d+) > \Z")
# "unknown word" was seen on this G5; the others are common firmware messages.
DEFAULT_ERROR_PATTERNS = (r"unknown word", r"DEFAULT CATCH", r"underflow")
PAGER_RE = re.compile(r"More \[<space>,<cr>,q,a\]")
# If the pager prompt were misdetected, a space in the line buffer is harmless.
PAGER_KEY = b" "

# Executing these needs "#! confirm". Inside a colon definition they are only
# compiled; the defined word then counts as dangerous itself.
DANGEROUS = frozenset("""
! c! w! l! x! +! rb! rw! rl! rx! fill erase blank move cmove cmove>
setenv $setenv set-default set-defaults reset-nvram nvstore nvedit nvrecover
nvrun nvalias $nvalias nvunalias $nvunalias reset-all reset boot mac-boot bye
shut-down $call-method call-method execute io input output open-dev open-package
$open-package
""".split())
STRING_WORDS = {'"': '"', '."': '"', 's"': '"', 'abort"': '"', ".(": ")", "(": ")"}


class LintError(Exception):
    pass


class Abort(Exception):
    """Stops the current operation; the message says whether the line ran."""


# --------------------------------------------------------------------------- lint

@dataclass
class ForthState:
    compiling: bool = False
    current: str | None = None
    body_dangerous: bool = False
    tainted: set[str] = field(default_factory=set)


def forth_tokens(line: str):
    """Tokens of one line, without comments and string bodies."""
    i, n = 0, len(line)
    while i < n:
        while i < n and line[i] == " ":
            i += 1
        if i >= n:
            return
        j = i
        while j < n and line[j] != " ":
            j += 1
        tok = line[i:j]
        low = tok.lower()
        if low == "\\":
            return
        closer = STRING_WORDS.get(low)
        if closer:
            end = line.find(closer, j + 1)
            if end < 0:
                raise LintError(f"'{tok}' is not closed on this line")
            i = end + 1
            continue
        yield tok
        i = j


def analyze(line: str, st: ForthState) -> list[str]:
    """Update the compile state for one line; return dangerous words it executes."""
    executed: list[str] = []
    want_name = False
    for tok in forth_tokens(line):
        low = tok.lower()
        if want_name:
            st.current, want_name = low, False
            continue
        if low == ":":
            if st.compiling:
                raise LintError("':' inside a colon definition")
            st.compiling, st.body_dangerous, want_name = True, False, True
            continue
        if low == ";":
            if not st.compiling:
                raise LintError("';' outside a colon definition")
            if st.body_dangerous and st.current:
                st.tainted.add(st.current)
            st.compiling, st.current = False, None
            continue
        danger = low in DANGEROUS or low in st.tainted
        if st.compiling:
            st.body_dangerous |= danger
        elif danger:
            executed.append(tok)
    if want_name:
        raise LintError("':' without a name")
    return executed


def check_chars(text: str, where: str) -> list[str]:
    errors = []
    for col, ch in enumerate(text, 1):
        if ch == "\t":
            errors.append(f"{where}, column {col}: tab (use spaces)")
        elif not " " <= ch <= "~":
            errors.append(f"{where}, column {col}: {ch!r} is not printable ASCII")
    return errors


@dataclass
class Step:
    lineno: int
    text: str
    compiling_after: bool
    danger: list[str]
    expect: list[re.Pattern] = field(default_factory=list)
    reject: list[re.Pattern] = field(default_factory=list)
    depth: int | None = None
    timeout: float | None = None
    confirm: str | None = None
    multiline: bool = False
    range: tuple[int, int] | None = None
    notes: list[str] = field(default_factory=list)


def _directive(text: str, pending: dict) -> None:
    m = re.fullmatch(r"#!\s*([a-z-]+)(?:\s+(.*))?", text)
    if not m:
        raise LintError("malformed directive")
    name, arg = m.group(1), (m.group(2) or "").strip()
    if name in ("expect", "reject"):
        if not arg:
            raise LintError(f"'{name}' needs a regular expression")
        try:
            pending.setdefault(name, []).append(re.compile(arg))
        except re.error as e:
            raise LintError(f"bad regular expression: {e}") from None
        return
    if name == "note":
        pending.setdefault("notes", []).append(arg)
        return
    if name not in ("depth", "timeout", "confirm", "multiline", "range"):
        raise LintError(f"unknown directive '{name}'")
    if name in pending:
        raise LintError(f"'{name}' given twice for the same line")
    if name == "range":
        parts = arg.split()
        if len(parts) != 2 or not all(x.isdigit() for x in parts) or int(parts[0]) > int(parts[1]):
            raise LintError("'range' needs two whole numbers LO HI with LO <= HI")
        pending["range"] = (int(parts[0]), int(parts[1]))
    elif name == "multiline":
        if arg:
            raise LintError("'multiline' takes no argument")
        pending["multiline"] = True
    elif name == "confirm":
        if not arg:
            raise LintError("'confirm' needs a reason")
        pending["confirm"] = arg
    elif name == "depth":
        if not arg.isdigit():
            raise LintError("'depth' needs a whole number")
        pending["depth"] = int(arg)
    else:
        try:
            value = float(arg)
        except ValueError:
            raise LintError("'timeout' needs seconds") from None
        if value <= 0:
            raise LintError("'timeout' must be positive")
        pending["timeout"] = value


def parse_script(source: str, state: ForthState | None = None) -> tuple[list[Step], ForthState]:
    """Lint a script. Raises LintError listing every problem."""
    st = copy.deepcopy(state) if state else ForthState()
    steps: list[Step] = []
    errors: list[str] = []
    pending: dict = {}
    for lineno, raw in enumerate(source.splitlines(), 1):
        where = f"line {lineno}"
        char_errors = check_chars(raw, where)
        if char_errors:
            errors += char_errors
            continue
        text = raw.strip()
        if not text:
            continue
        if text.startswith("#!"):
            try:
                _directive(text, pending)
            except LintError as e:
                errors.append(f"{where}: {e}")
            continue
        if text == "\\" or text.startswith("\\ "):
            continue
        if len(text) > MAX_LINE:
            errors.append(f"{where}: {len(text)} characters (max {MAX_LINE}); split the line")
        try:
            danger = analyze(text, st)
        except LintError as e:
            errors.append(f"{where}: {e}")
            pending = {}
            continue
        step = Step(lineno, text, st.compiling, danger, **pending)
        pending = {}
        if danger and not step.confirm:
            errors.append(f"{where}: executes {', '.join(danger)}; "
                          "put a '#! confirm <reason>' line before it")
        if step.compiling_after and (step.expect or step.reject or step.depth is not None
                                     or step.multiline or step.range):
            errors.append(f"{where}: expect/reject/depth/multiline/range don't apply inside a "
                          "definition")
        steps.append(step)
    if pending:
        errors.append("directives at the end of the file have no line to apply to")
    if st.compiling:
        errors.append(f"definition '{st.current}' is not closed with ';'")
    if errors:
        raise LintError("\n".join(errors))
    return steps, st


# --------------------------------------------------------------------- transport

class SessionLog:
    def __init__(self, path: Path | None):
        self.path = path
        self._fh = None
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = path.open("a", encoding="utf-8")

    def write(self, kind: str, message: str) -> None:
        if self._fh:
            stamp = dt.datetime.now().strftime("%H:%M:%S.%f")[:-3]
            self._fh.write(f"{stamp} {kind:<7} {message}\n")
            self._fh.flush()

    def close(self) -> None:
        if self._fh:
            self._fh.close()
            self._fh = None


class TelnetTransport:
    """Minimal telnet client: accepts the server's echo, refuses other options."""

    def __init__(self, host: str, port: int, log: SessionLog,
                 connect_timeout: float = 120.0, retry_interval: float = 0.2):
        self.log = log
        deadline = time.monotonic() + connect_timeout
        while True:
            try:
                self.sock = socket.create_connection((host, port), timeout=2)
                break
            except OSError as e:
                if time.monotonic() >= deadline:
                    raise ConnectionError(f"no telnet answer from {host}:{port} "
                                          f"within {connect_timeout:g} s ({e})") from None
                time.sleep(retry_interval)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._state = "data"
        self._cmd = 0
        self._answered: set[tuple[int, int]] = set()
        log.write("connect", f"{host}:{port}")

    def send(self, data: bytes) -> None:
        self.sock.sendall(data.replace(b"\xff", b"\xff\xff"))

    def recv(self, timeout: float) -> bytes:
        self.sock.settimeout(max(timeout, 0.001))
        try:
            raw = self.sock.recv(4096)
        except (socket.timeout, TimeoutError):
            return b""
        if not raw:
            raise ConnectionError("Open Firmware closed the telnet connection")
        self.log.write("raw-in", repr(raw))
        return self._parse(raw)

    def _parse(self, raw: bytes) -> bytes:
        out = bytearray()
        for b in raw:
            if self._state == "data":
                if b == IAC:
                    self._state = "iac"
                elif b != 0:
                    out.append(b)
            elif self._state == "iac":
                if b == IAC:
                    out.append(IAC)
                    self._state = "data"
                elif b in TELNET_CMD:
                    self._cmd, self._state = b, "opt"
                elif b == SB:
                    self._state = "sb"
                else:
                    self._state = "data"
            elif self._state == "opt":
                self._negotiate(self._cmd, b)
                self._state = "data"
            elif self._state == "sb":
                if b == IAC:
                    self._state = "sb-iac"
            else:
                self._state = "data" if b == SE else "sb"
        return bytes(out)

    def _negotiate(self, cmd: int, opt: int) -> None:
        self.log.write("telnet", f"server {TELNET_CMD[cmd]} {opt}")
        if cmd in (WONT, DONT) or (cmd, opt) in self._answered:
            return  # never answer refusals: avoids negotiation loops
        self._answered.add((cmd, opt))
        if cmd == WILL:
            reply = DO if opt in (OPT_ECHO, OPT_SGA) else DONT
        else:
            reply = WILL if opt == OPT_SGA else WONT
        self.sock.sendall(bytes([IAC, reply, opt]))
        self.log.write("telnet", f"client {TELNET_CMD[reply]} {opt}")

    def close(self) -> None:
        try:
            self.sock.close()
        finally:
            self.log.write("close", "")


# ----------------------------------------------------------------------- console

def generic_prompt(text: str) -> str:
    return re.sub(r"\d+ ([>\]]) ", r"N \1 ", text)


class Screen:
    """Minimal terminal model of Open Firmware's console.

    The line editor redraws its input line with CR, backspace and the ANSI
    sequences ESC[nC, ESC[nD and ESC[K (observed on PowerMac7,2, Boot ROM
    5.1.5f0). Anything else is counted as an oddity, which stops verification.
    """

    def __init__(self):
        self.lines = [""]
        self.row = 0
        self.col = 0
        self.oddities = 0
        self.last_oddity = ""
        self._esc: bytearray | None = None

    @property
    def line(self) -> str:
        return self.lines[self.row]

    @property
    def shown(self) -> str:
        """Current line as displayed: spaces after the cursor look like nothing."""
        return self.line[:max(self.col, len(self.line.rstrip(" ")))]

    def at_end(self) -> bool:
        return self.col >= len(self.line.rstrip(" "))

    def state(self) -> tuple:
        return self.row, self.shown, self.col, self.oddities

    def _odd(self, what: str) -> None:
        self.oddities += 1
        self.last_oddity = what

    def feed(self, data: bytes) -> None:
        for b in data:
            if self._esc is not None:
                self._esc.append(b)
                if len(self._esc) == 1 and b != 0x5B:
                    self._odd(f"ESC {chr(b)!r}")
                    self._esc = None
                elif len(self._esc) > 1 and 0x40 <= b <= 0x7E:
                    self._csi(self._esc[1:-1].decode("latin-1"), chr(b))
                    self._esc = None
                elif len(self._esc) > 12:
                    self._odd("overlong escape sequence")
                    self._esc = None
            elif b == 0x1B:
                self._esc = bytearray()
            elif b == 0x0D:
                self.col = 0
            elif b == 0x0A:
                self.row += 1
                if self.row == len(self.lines):
                    self.lines.append("")
            elif b == 0x08:
                self.col = max(0, self.col - 1)
            elif 0x20 <= b <= 0x7E:
                line = self.line.ljust(self.col)
                self.lines[self.row] = line[:self.col] + chr(b) + line[self.col + 1:]
                self.col += 1
            else:
                self._odd(f"control byte 0x{b:02x}")

    def _csi(self, params: str, final: str) -> None:
        if final in "CD" and (params == "" or params.isdigit()):
            n = int(params or 1)
            self.col = self.col + n if final == "C" else max(0, self.col - n)
        elif final == "K" and params in ("", "0"):
            self.lines[self.row] = self.line[:self.col]
        else:
            self._odd(f"ESC[{params}{final}")


@dataclass
class Calibration:
    version: str
    created: str
    host: str
    newline: str
    error_response: str
    ok_on_error: bool
    compile_response: str

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Calibration":
        return cls(**json.loads(path.read_text(encoding="utf-8")))


def ask_yes(prompt: str) -> bool:
    return input(f"{prompt}\nType 'yes' to send it, anything else stops: ").strip() == "yes"


class Console:
    def __init__(self, transport, log: SessionLog, *, newline: str = "cr",
                 confirm: Callable[[str], bool] = ask_yes, say: Callable[[str], None] = print,
                 settle: float = 0.3, echo_timeout: float = 3.0, chunk: int = 8,
                 compile_idle: float = 0.8, response_timeout: float = 10.0,
                 view: Path | None = None, error_patterns: list[str] = ()):
        self.t = transport
        self.log = log
        self.newline_name = newline
        self.newline = NEWLINES[newline]
        self.confirm = confirm
        self.say = say
        self.settle = settle
        self.echo_timeout = echo_timeout
        self.chunk = chunk
        self.compile_idle = compile_idle
        self.response_timeout = response_timeout
        self.screen = Screen()
        self.prompt_line: str | None = None  # input line after the last response
        self.state = ForthState()
        self.needs_sync = True
        self.error_patterns = [re.compile(p) for p in (*DEFAULT_ERROR_PATTERNS, *error_patterns)]
        self._view_fh = view.open("a", encoding="utf-8") if view else None

    # -- low level

    def close(self) -> None:
        if self._view_fh:
            self._view_fh.close()
            self._view_fh = None

    def _view(self, text: str) -> None:
        """Readable transcript, as the G5 screen would show it (for tail -f)."""
        if self._view_fh and text:
            self._view_fh.write(text if text.endswith("\n") else text + "\n")
            self._view_fh.flush()

    def _send(self, data: bytes, what: str) -> None:
        self.log.write("send", f"{what} {data!r}")
        self.t.send(data)

    def _recv(self, timeout: float) -> bytes:
        data = self.t.recv(timeout)
        if data:
            self.screen.feed(data)
        return data

    def read_for(self, seconds: float) -> bytes:
        got = bytearray()
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            got += self._recv(left)
        return bytes(got)

    def start(self) -> str:
        """Read the greeting; remember the prompt if Open Firmware shows one."""
        self.read_for(1.0)
        if PROMPT_LINE_RE.match(self.screen.shown) and self.screen.at_end():
            self.prompt_line = self.screen.shown
        self._view("\n".join(self.screen.lines[:self.screen.row]))
        return "\n".join(self.screen.lines)

    def send_verified(self, text: str, enter: bool = True) -> None:
        """Type a line; press Enter only if Open Firmware shows exactly that line."""
        before = self.screen.state()
        self.read_for(self.settle)
        if self.screen.state() != before:
            raise Abort(f"unexpected output before sending (screen line {self.screen.shown!r}). "
                        "Nothing was sent.")
        start = self.screen.shown
        ready = PROMPT_LINE_RE.match(start) if self.prompt_line is None else start == self.prompt_line
        if not (ready and self.screen.at_end()):
            raise Abort(f"input line is not at an empty prompt ({start!r}). Nothing was sent.")
        row, odd, full = self.screen.row, self.screen.oddities, start + text
        data = text.encode("ascii")
        for pos in range(0, len(data), self.chunk):
            part = data[pos:pos + self.chunk]
            self._send(part, "chars")
            want = start + text[:pos + len(part)]
            deadline = time.monotonic() + self.echo_timeout
            while not (self.screen.shown == want and self.screen.at_end()):
                if self.screen.row != row or self.screen.oddities != odd:
                    self._cancel(text, start, "unexpected terminal output")
                if not full.startswith(self.screen.shown):
                    self._cancel(text, start, "screen shows a different line")
                left = deadline - time.monotonic()
                if left <= 0:
                    self._cancel(text, start, "echo timed out")
                self._recv(left)
        self.read_for(0.15)
        if not (self.screen.row == row and self.screen.shown == full and self.screen.at_end()
                and self.screen.oddities == odd):
            self._cancel(text, start, "screen changed after typing")
        self.log.write("echo-ok", repr(text))
        if enter:
            self._send(self.newline, "enter")

    def _cancel(self, text: str, start: str, reason: str) -> None:
        shown = self.screen.shown
        self._send(CTRL_U, "erase")
        self.read_for(self.settle)
        erased = self.screen.shown == start and self.screen.at_end()
        self.needs_sync = True
        self.log.write("erase", f"screen line now {self.screen.shown!r}, erased={erased}")
        self._view(f"{shown}    <- {reason}: erased with Ctrl-U, NOT executed")
        raise Abort(f"{reason} for {text!r} (screen line {shown!r}"
                    + (f", {self.screen.last_oddity}" if self.screen.oddities else "") + "). "
                    + ("Sent Ctrl-U; the line is erased on screen. " if erased else
                       "Sent Ctrl-U but the erase is NOT confirmed: check the G5 screen. ")
                    + "Enter was NOT sent; the line did not run.")

    def collect(self, compiling: bool, timeout: float) -> str:
        """Read until a new prompt (or idle while compiling); return the rendered reply."""
        first_row, prefix = self.screen.row, self.screen.shown
        answered = None
        last = time.monotonic()
        deadline = last + timeout
        while True:
            line = self.screen.shown
            if PAGER_RE.search(line) and (self.screen.row, line) != answered:
                answered = (self.screen.row, line)
                self._send(PAGER_KEY, "pager")
            prompt = (self.screen.row > first_row and PROMPT_LINE_RE.match(line)
                      and self.screen.at_end())
            idle = compiling and self.screen.at_end() and time.monotonic() - last >= self.compile_idle
            if prompt or idle:
                before = self.screen.state()
                self.read_for(0.2)
                if self.screen.state() == before:
                    break
                last = time.monotonic()
                continue
            left = deadline - time.monotonic()
            if left <= 0:
                self.needs_sync = True
                raise Abort(f"no complete response within {timeout:g} s: "
                            f"{self._render(first_row, prefix)!r}. The line was sent and may have run.")
            if self._recv(min(0.05, left)):
                last = time.monotonic()
        self.prompt_line = self.screen.shown
        done = self.screen.lines[first_row:self.screen.row]
        self._view("\n".join(done) if done else self.screen.shown)
        text = self._render(first_row, prefix)
        self.log.write("resp", repr(text))
        return text

    def _render(self, first_row: int, prefix: str) -> str:
        rows = self.screen.lines[first_row:self.screen.row] + [self.screen.shown]
        head = rows[0][len(prefix):] if rows[0].startswith(prefix) else rows[0]
        return "\n".join([head] + rows[1:])

    def line(self, text: str, compiling: bool, timeout: float | None = None) -> str:
        self.send_verified(text)
        return self.collect(compiling, timeout or self.response_timeout)

    # -- checks

    def _expect_ok(self, resp: str, out: str, label: str) -> None:
        m = OK_ONE_ROW_RE.match(resp)
        if not m or m.group("out").strip() != out or m.group("depth") != "0":
            raise Abort(f"probe step '{label}': expected output {out!r} and 'ok' at depth 0, "
                        f"got {resp!r}. Not calibrated.")

    def sync(self, calib: Calibration) -> None:
        """Confirm Open Firmware sits at an empty interpreter prompt."""
        resp = self.line("", compiling=True, timeout=5)
        m = OK_ONE_ROW_RE.match(resp)
        if m and not m.group("out").strip() and m.group("depth") == "0":
            self.state.compiling, self.state.current = False, None
            self.needs_sync = False
            return
        if generic_prompt(resp) == generic_prompt(calib.compile_response):
            raise Abort("Open Firmware is inside a colon definition. Finish it with ';' "
                        "or check the screen, then try again.")
        raise Abort(f"Open Firmware is not at a clean prompt (stack not empty?): {resp!r}")

    # -- probe

    def probe(self, host: str) -> Calibration:
        self.say("Probe: harmless lines only (arithmetic, an unknown word, "
                 "a test word defined in RAM).")
        self._expect_ok(self.line("", compiling=True, timeout=5), "", "empty line")
        self._expect_ok(self.line("1 2 + .", compiling=False), "3", "1 2 + .")

        start = self.screen.shown
        self.send_verified("7 .", enter=False)
        self._send(CTRL_U, "erase")
        self.read_for(self.settle)
        if not (self.screen.shown == start and self.screen.at_end()):
            raise Abort(f"Ctrl-U did not erase the line on screen ({self.screen.shown!r}). "
                        "Enter was not sent. Not calibrated; don't run scripts.")
        self._send(self.newline, "enter")
        self._expect_ok(self.collect(compiling=False, timeout=self.response_timeout),
                        "", "Enter after Ctrl-U")

        error_response = self.line("ofwc-no-such-word", compiling=False)
        ok_on_error = bool(OK_RE.match(error_response))

        compile_response = self.line(": ofwc-probe-def", compiling=True)
        self._expect_ok(self.line("7 ;", compiling=False), "", "7 ;")
        self._expect_ok(self.line("ofwc-probe-def .", compiling=False), "7", "ofwc-probe-def .")
        self.needs_sync = False

        calib = Calibration(VERSION, dt.datetime.now().isoformat(timespec="seconds"), host,
                            self.newline_name, error_response, ok_on_error, compile_response)
        self.say("  typed lines verified on screen; Ctrl-U erases (seen on screen and after Enter)")
        self.say(f"  error response:  {error_response!r}")
        covered = any(p.search(error_response) for p in self.error_patterns)
        self.say("  'ok' after errors: " + ("no" if not ok_on_error else
                 "yes, covered by the error patterns" if covered else
                 "yes, and no error pattern matches: add one with %error-pattern"))
        self.say(f"  compile response: {compile_response!r}")
        return calib

    # -- scripts and manual lines

    def require(self, calib: Calibration | None) -> Calibration:
        if calib is None:
            raise Abort("No calibration. Run %probe first.")
        if calib.newline != self.newline_name:
            raise Abort(f"Calibration used newline '{calib.newline}', this session "
                        f"'{self.newline_name}'. Probe again.")
        if calib.ok_on_error and not any(p.search(calib.error_response) for p in self.error_patterns):
            raise Abort("This firmware prints 'ok' after errors and no error pattern matches the "
                        f"probe's error response {calib.error_response!r}. Add one with "
                        "%error-pattern REGEX.")
        return calib

    def classify(self, resp: str, multiline: bool) -> tuple[str, re.Match | None, str]:
        """Return (problem, match, output); problem is empty for a clean reply."""
        whole = OK_RE.match(resp)
        out = whole.group("out").strip() if whole else resp.strip()
        for p in self.error_patterns:
            if p.search(out):
                return f"error text {p.pattern!r} in the reply", whole, out
        if not whole:
            return "no 'ok' from Open Firmware", None, out
        if not multiline and not OK_ONE_ROW_RE.match(resp):
            return ("the reply spans several rows, which is how errors look on this firmware "
                    "(mark the line '#! multiline' if that output is expected)"), whole, out
        return "", whole, out

    def run(self, steps: list[Step], calib: Calibration | None) -> None:
        calib = self.require(calib)
        self.sync(calib)
        for step in steps:
            for note in step.notes:
                self.say(f"  note {step.lineno:>4}  {note}")
            if step.confirm:
                question = (f"\nLine {step.lineno} executes {', '.join(step.danger)}:\n"
                            f"    {step.text}\nReason: {step.confirm}")
                if not self.confirm(question):
                    raise Abort(f"line {step.lineno} not confirmed; stopped before sending it.")
            # Track definitions before sending: a word that may have been defined
            # stays marked as dangerous even if the script stops here.
            analyze(step.text, self.state)
            try:
                resp = self.line(step.text, step.compiling_after, step.timeout)
                out = self._check(step, resp, calib)
            except Abort as e:
                self.needs_sync = True
                raise Abort(f"line {step.lineno}: {e}") from None
            self.say(f"  ok   {step.lineno:>4}  {step.text}" + (f"\n{out}" if out else ""))
        self.say("Script finished.")

    def _check(self, step: Step, resp: str, calib: Calibration) -> str:
        if step.compiling_after:
            if generic_prompt(resp) != generic_prompt(calib.compile_response):
                raise Abort(f"unexpected response inside a definition: {resp!r}. "
                            "The line was sent; check the definition state.")
            return ""
        problem, m, out = self.classify(resp, step.multiline)
        if problem:
            raise Abort(f"{problem}: {resp!r}. The line ran; stopped before the next one.")
        want = step.depth if step.depth is not None else 0
        if int(m.group("depth")) != want:
            raise Abort(f"stack depth {m.group('depth')}, expected {want}. Output: {out!r}")
        for p in step.expect:
            if not p.search(out):
                raise Abort(f"expected {p.pattern!r}, got {out!r}")
        for p in step.reject:
            if p.search(out):
                raise Abort(f"rejected {p.pattern!r} found in {out!r}")
        if step.range:
            lo, hi = step.range
            if not (out.isdigit() and lo <= int(out) <= hi):
                raise Abort(f"expected a number from {lo} to {hi}, got {out!r}")
        return out

    def manual(self, text: str, calib: Calibration | None) -> str:
        calib = self.require(calib)
        problems = check_chars(text, "input")
        if len(text) > MAX_LINE:
            problems.append(f"{len(text)} characters (max {MAX_LINE})")
        if problems:
            raise Abort("; ".join(problems) + ". Nothing was sent.")
        if self.needs_sync:
            self.sync(calib)
        st = copy.deepcopy(self.state)
        try:
            danger = analyze(text, st)
        except LintError as e:
            raise Abort(f"{e}. Nothing was sent.") from None
        if danger and not self.confirm(f"\nThis line executes {', '.join(danger)}:\n    {text}"):
            raise Abort("Not confirmed; nothing was sent.")
        self.state = st
        try:
            resp = self.line(text, st.compiling)
        except Abort:
            self.needs_sync = True
            raise
        if not st.compiling:
            problem, _, _ = self.classify(resp, multiline=False)
            if problem:
                resp += f"\n({problem})"
        return resp


# --------------------------------------------------------------------------- hold

class UnixTransport:
    """Attach to a running 'hold' process instead of Open Firmware directly."""

    def __init__(self, path: Path, log: SessionLog):
        self.log = log
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(str(path))
        log.write("attach", str(path))

    def send(self, data: bytes) -> None:
        self.sock.sendall(data)

    def recv(self, timeout: float) -> bytes:
        self.sock.settimeout(max(timeout, 0.001))
        try:
            raw = self.sock.recv(4096)
        except (socket.timeout, TimeoutError):
            return b""
        if not raw:
            raise ConnectionError("the hold process closed the connection")
        self.log.write("raw-in", repr(raw))
        return raw

    def close(self) -> None:
        self.sock.close()
        self.log.write("detach", "")


def hold(transport: TelnetTransport, path: Path, log: SessionLog,
         stop: threading.Event | None = None, say: Callable[[str], None] = print) -> None:
    """Keep the one telnet connection open and relay it to one client at a time.

    A newly attached client first receives everything Open Firmware sent so far,
    so its screen model starts from the real state.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_socket():
        path.unlink()
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(path))
    os.chmod(path, 0o600)
    own_inode = path.stat().st_ino
    srv.listen(1)
    sel = selectors.DefaultSelector()
    sel.register(transport.sock, selectors.EVENT_READ, "of")
    sel.register(srv, selectors.EVENT_READ, "listen")
    history = bytearray()
    client = None

    def detach(reason: str) -> None:
        nonlocal client
        sel.unregister(client)
        client.close()
        client = None
        log.write("detach", reason)
        say(f"Client detached ({reason}); the telnet connection stays open.")

    try:
        while not (stop and stop.is_set()):
            for key, _ in sel.select(timeout=0.2):
                if key.data == "of":
                    data = transport.recv(0.01)
                    history += data
                    if client and data:
                        try:
                            client.sendall(data)
                        except OSError:
                            detach("send failed")
                elif key.data == "listen":
                    conn, _ = srv.accept()
                    if client:
                        conn.close()
                        log.write("refuse", "a client is already attached")
                        continue
                    client = conn
                    sel.register(conn, selectors.EVENT_READ, "client")
                    conn.sendall(bytes(history))
                    log.write("attach", f"replayed {len(history)} bytes")
                    say("Client attached.")
                else:
                    try:
                        data = client.recv(4096)
                    except OSError:
                        data = b""
                    if not data:
                        detach("client closed")
                    else:
                        log.write("relay", repr(data))
                        transport.send(data)
    finally:
        if client:
            client.close()
        sel.close()
        srv.close()
        # A stale holder (G5 switched off unnoticed) must not remove a newer
        # holder's socket at the same path.
        try:
            if path.is_socket() and path.stat().st_ino == own_inode:
                path.unlink()
        except FileNotFoundError:
            pass


# --------------------------------------------------------------------------- CLI

HELP = """Lines without % are sent to Open Firmware (verified on its screen before Enter).
  %probe            calibrate on this firmware (harmless lines; required once)
  %lint FILE        check a script without sending it
  %run FILE         lint, then run a script line by line
  %sync             check that Open Firmware is at an empty prompt
  %error-pattern RX add an error text to stop on (without RX: list them)
  %help             this text
  %quit             leave the session"""


def lint_file(path: Path, tainted: set[str] | None = None) -> tuple[list[Step], str]:
    """Scripts always start at the interpreter level (run() syncs first)."""
    source = path.read_text(encoding="utf-8")
    steps, _ = parse_script(source, ForthState(tainted=set(tainted or ())))
    return steps, hashlib.sha256(source.encode("utf-8")).hexdigest()


def repl(console: Console, host: str, calib_path: Path, first: list[str]) -> None:
    calib = None
    if calib_path.exists():
        try:
            calib = Calibration.load(calib_path)
            console.say(f"Calibration loaded from {calib_path} ({calib.created}).")
        except (OSError, ValueError, TypeError) as e:
            console.say(f"Calibration file {calib_path} is unusable ({e}); run %probe.")
    else:
        console.say("No calibration yet: run %probe first.")
    console.say(HELP)
    try:
        import readline  # noqa: F401  (line editing for input())
    except ImportError:
        pass
    queue = list(first)
    while True:
        try:
            raw = queue.pop(0) if queue else input("ofw> ")
        except EOFError:
            break
        text = raw.strip()
        console.log.write("input", repr(text))
        try:
            if text.startswith("%"):
                cmd, _, arg = text[1:].partition(" ")
                arg = arg.strip()
                if cmd in ("quit", "exit"):
                    break
                elif cmd == "help":
                    console.say(HELP)
                elif cmd == "probe":
                    calib = console.probe(host)
                    calib.save(calib_path)
                    console.say(f"Calibration saved to {calib_path}.")
                elif cmd == "sync":
                    console.sync(console.require(calib))
                    console.say("Open Firmware is at an empty prompt.")
                elif cmd == "error-pattern":
                    if arg:
                        console.error_patterns.append(re.compile(arg))
                        console.log.write("errpat", arg)
                    console.say("Error patterns: " + ", ".join(p.pattern for p in console.error_patterns))
                elif cmd in ("lint", "run") and arg:
                    steps, digest = lint_file(Path(arg).expanduser(), console.state.tainted)
                    console.log.write(cmd, f"{arg} sha256={digest} lines={len(steps)}")
                    console.say(f"{arg}: {len(steps)} lines, lint passed, sha256 {digest[:16]}...")
                    if cmd == "run":
                        console.run(steps, calib)
                else:
                    console.say(f"Unknown command {text!r}.\n{HELP}")
            elif text:
                console.say(console.manual(text, calib))
        except ConnectionError as e:
            console.log.write("stop", str(e))
            console.say(f"STOP: {e}")
            break
        except (Abort, LintError, OSError, re.error) as e:
            console.log.write("stop", str(e))
            console.say(f"STOP: {e}")
        except KeyboardInterrupt:
            console.needs_sync = True
            console.say("\nInterrupted. A line may have been in progress; %sync before continuing.")


def _log_path(arg: Path | None, stem: str) -> Path:
    return arg or LOG_DIR / f"{stem}-{dt.datetime.now():%Y%m%d-%H%M%S}.log"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Screen-verified Open Firmware console over telnet.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_lint = sub.add_parser("lint", help="check scripts without connecting")
    p_lint.add_argument("scripts", nargs="+", type=Path)

    p_hold = sub.add_parser("hold", help="own the telnet connection; sessions attach with --via")
    p_hold.add_argument("--host", required=True, help="IP given to Open Firmware in the io line")
    p_hold.add_argument("--port", type=int, default=23)
    p_hold.add_argument("--connect-timeout", type=float, default=120.0)
    p_hold.add_argument("--socket", type=Path, default=DEFAULT_SOCKET)
    p_hold.add_argument("--log", type=Path, help="log file (default: logs/ofw-hold-<time>.log)")

    p_ses = sub.add_parser("session", help="open the verified console")
    target = p_ses.add_mutually_exclusive_group(required=True)
    target.add_argument("--host", help="connect to Open Firmware directly (one connection per io)")
    target.add_argument("--via", type=Path, nargs="?", const=DEFAULT_SOCKET, metavar="SOCKET",
                        help="attach to a running 'hold' process (default socket: logs/ofw.sock)")
    p_ses.add_argument("--port", type=int, default=23)
    p_ses.add_argument("--connect-timeout", type=float, default=120.0)
    p_ses.add_argument("--newline", choices=sorted(NEWLINES), default="cr")
    p_ses.add_argument("--calibration", type=Path, default=DEFAULT_CALIBRATION)
    p_ses.add_argument("--error-pattern", action="append", default=[], metavar="REGEX",
                       help="extra error text to stop on (repeatable)")
    p_ses.add_argument("--log", type=Path, help="log file (default: logs/ofw-<time>.log)")
    p_ses.add_argument("--probe", action="store_true", help="run %%probe right after connecting")
    p_ses.add_argument("--run", type=Path, metavar="SCRIPT", help="run a script after connecting")
    args = ap.parse_args(argv)

    if args.cmd == "lint":
        failed = False
        for path in args.scripts:
            try:
                steps, digest = lint_file(path)
                print(f"{path}: {len(steps)} lines, ok, sha256 {digest}")
            except (LintError, OSError) as e:
                failed = True
                print(f"{path}:\n{e}")
        return 1 if failed else 0

    if args.cmd == "hold":
        log = SessionLog(_log_path(args.log, "ofw-hold"))
        print(f"Waiting for Open Firmware telnet at {args.host}:{args.port} "
              f"(up to {args.connect_timeout:g} s) ...")
        try:
            transport = TelnetTransport(args.host, args.port, log, args.connect_timeout)
        except ConnectionError as e:
            print(e)
            log.close()
            return 1
        print(f"Holding the telnet connection. Attach with: session --via {args.socket}")
        try:
            hold(transport, args.socket, log)
        except ConnectionError as e:
            print(f"STOP: {e}")
        except KeyboardInterrupt:
            pass
        finally:
            transport.close()
            log.close()
            print("Telnet connection closed. A new one needs a G5 restart and a new io line.")
        return 0

    log_path = _log_path(args.log, "ofw")
    view_path = log_path.with_suffix(".screen.txt")
    log = SessionLog(log_path)
    log.write("start", f"ofw_console {VERSION} host={args.host} via={args.via} "
                       f"newline={args.newline}")
    print(f"Log: {log_path}\nLive view: tail -f {view_path}")
    try:
        if args.via:
            transport = UnixTransport(args.via, log)
        else:
            print(f"Waiting for Open Firmware telnet at {args.host}:{args.port} "
                  f"(up to {args.connect_timeout:g} s) ...")
            transport = TelnetTransport(args.host, args.port, log, args.connect_timeout)
    except OSError as e:
        print(e if args.host else f"No hold process at {args.via} ({e}).")
        log.close()
        return 1
    console = Console(transport, log, newline=args.newline, view=view_path,
                      error_patterns=args.error_pattern)
    banner = console.start()
    if banner.strip():
        print("\n".join(banner.rstrip().splitlines()[-3:]))
    first = (["%probe"] if args.probe else []) + ([f"%run {args.run}"] if args.run else [])
    try:
        repl(console, args.host or "via hold", args.calibration, first)
    finally:
        transport.close()
        console.close()
        log.close()
        if args.via:
            print("Detached; the hold process keeps the telnet connection.")
        else:
            print("Disconnected. Open Firmware accepts no second telnet connection: restart "
                  "the G5 and type the io line again for a new session.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
