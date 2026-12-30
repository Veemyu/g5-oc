"""Tests for ofw_console against a simulated Open Firmware telnet console.

The simulator models assumed firmware behaviour (echo, ok prompt, Ctrl-U,
pager, compile prompt). It tests the client's safety logic, not the real G5;
%probe records the real firmware's behaviour.
"""

import re
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ofw_console as oc  # noqa: E402


class MockOF:
    """ansi=True copies the redraw sequences captured from the real G5 firmware."""

    def __init__(self, ok_on_error=False, ansi=False):
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.ok_on_error = ok_on_error
        self.ansi = ansi
        self.plen = 4
        self.corrupt_at = None
        self.echo_count = 0
        self.executed = []
        self.received = bytearray()
        self.writes = []
        self.stack = []
        self.defs = {}
        self.compiling = None
        self.body = []
        threading.Thread(target=self._serve, daemon=True).start()

    def _prompt(self, text=None):
        text = text or f"{len(self.stack)} > ".encode()
        self.plen = len(text)
        redraw = b"\r\x1b[%dC\x1b[K\r\x1b[%dC" % (self.plen, self.plen) if self.ansi else b""
        return b"\r\n" + text + redraw

    def _redraw(self, line=b""):
        return b"\r\x1b[%dC" % self.plen + line + b"\x1b[K" if self.ansi else b""

    def _serve(self):
        conn, _ = self.srv.accept()
        self.conn = conn
        conn.sendall(bytes([oc.IAC, oc.WILL, oc.OPT_ECHO, oc.IAC, oc.WILL, oc.OPT_SGA])
                     + b" ok" + self._prompt())
        line, skip, pager_wait = bytearray(), 0, False
        while True:
            try:
                data = conn.recv(1024)
            except OSError:
                return
            if not data:
                return
            for b in data:
                if skip:
                    skip -= 1
                    continue
                if b == oc.IAC:
                    skip = 2
                    continue
                self.received.append(b)
                if pager_wait:
                    pager_wait = False
                    erase = b"\r\x1b[K" if self.ansi else b"\r\n"
                    conn.sendall(erase + b"line3 ok" + self._prompt())
                elif b == 0x15:
                    conn.sendall(self._redraw() if self.ansi else b"\b \b" * len(line))
                    line.clear()
                elif b == 0x0D:
                    pager_wait = self._execute(bytes(line))
                    line.clear()
                elif b not in (0x0A, 0x00):
                    line.append(b)
                    echo = bytes([b])
                    if self.corrupt_at == self.echo_count:
                        echo = b"X"
                    self.echo_count += 1
                    conn.sendall(echo)

    def _word(self, t, out):
        try:
            self.stack.append(int(t, 16))
            return True
        except ValueError:
            pass
        if t == "+":
            self.stack.append(self.stack.pop() + self.stack.pop())
        elif t == "hex":
            pass
        elif t == "cr":
            out.append("\r\n")
        elif t == ".":
            out.append(f"{self.stack.pop():x} ")
        elif t == "l!":
            addr, value = self.stack.pop(), self.stack.pop()
            self.writes.append((addr, value))
        elif t in self.defs:
            return all(self._word(bt, out) for bt in self.defs[t])
        else:
            return False
        return True

    def _execute(self, raw):
        text = raw.decode()
        self.executed.append(text)
        reply = self._redraw(raw)
        out, toks, i = [], text.split(), 0
        while i < len(toks):
            t = toks[i]
            i += 1
            if self.compiling is not None:
                if t == ";":
                    self.defs[self.compiling], self.compiling, self.body = self.body, None, []
                else:
                    self.body.append(t)
                continue
            if t == ":":
                self.compiling, self.body = toks[i], []
                i += 1
                continue
            if t == "pager-test":
                self.conn.sendall(reply + b" line1\r\nline2\r\nMore [<space>,<cr>,q,a] ?")
                return True
            if not self._word(t, out):
                self.stack.clear()
                self.compiling = None
                if self.ok_on_error:  # format seen on the G5
                    msg = f" \r\n{t}, unknown word\r\n ok".encode()
                else:
                    msg = f"\r\n{t} ?".encode()
                self.conn.sendall(reply + msg + self._prompt())
                return False
        if self.compiling is not None:
            self.conn.sendall(reply + b"  ok" + self._prompt(f"{len(self.stack)} ] ".encode()))
        else:
            self.conn.sendall(reply + b" " + "".join(out).encode() + b" ok" + self._prompt())
        return False

    def close(self):
        if hasattr(self, "conn"):
            self.conn.close()
        self.srv.close()


class ConsoleTest(unittest.TestCase):
    ok_on_error = False
    ansi = False

    def setUp(self):
        self.of = MockOF(ok_on_error=self.ok_on_error, ansi=self.ansi)
        self.log = oc.SessionLog(None)
        self.t = oc.TelnetTransport("127.0.0.1", self.of.port, self.log, connect_timeout=5)
        self.tmp = tempfile.TemporaryDirectory()
        self.view = Path(self.tmp.name) / "screen.txt"
        self.c = oc.Console(self.t, self.log, say=lambda s: None, confirm=lambda q: True,
                            settle=0.05, compile_idle=0.3, response_timeout=3, view=self.view)
        self.c.start()

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()
        self.t.close()
        self.of.close()

    def steps(self, source):
        return oc.parse_script(source)[0]

    def enters_after_last_erase(self):
        data = bytes(self.of.received)
        return data[data.rfind(b"\x15"):].count(b"\r")


class ProbeAndRun(ConsoleTest):
    def test_probe_records_firmware_behaviour(self):
        calib = self.c.probe("127.0.0.1")
        self.assertFalse(calib.ok_on_error)
        self.assertEqual(calib.compile_response, "  ok\n0 ] ")
        self.assertNotIn("7 .", self.of.executed)  # erased with Ctrl-U, never run

    def test_script_with_definition_depth_and_expect(self):
        calib = self.c.probe("127.0.0.1")
        before = len(self.of.executed)
        self.c.run(self.steps("hex\n#! expect ^3$\n1 2 + .\n: five\n5 ;\n"
                              "#! depth 1\nfive\n#! expect ^5$\n.\n"), calib)
        self.assertEqual(self.of.executed[before:],
                         ["", "hex", "1 2 + .", ": five", "5 ;", "five", "."])
        self.assertRegex(self.view.read_text(), r"(?m)^0 > 1 2 \+ \. 3 +ok$")

    def test_echo_mismatch_erases_and_never_presses_enter(self):
        calib = self.c.probe("127.0.0.1")
        self.of.corrupt_at = self.of.echo_count + 2
        before = len(self.of.executed)
        with self.assertRaisesRegex(oc.Abort, "did not run"):
            self.c.run(self.steps("1 2 + .\n3 4 + .\n"), calib)
        self.assertEqual(self.of.executed[before:], [""])  # only the sync line
        self.assertEqual(self.enters_after_last_erase(), 0)
        self.assertIn("NOT executed", self.view.read_text())

    def test_error_stops_before_next_line(self):
        calib = self.c.probe("127.0.0.1")
        with self.assertRaisesRegex(oc.Abort, "line 2: no 'ok'"):
            self.c.run(self.steps("1 2 + .\nnosuchword\n3 4 + .\n"), calib)
        self.assertNotIn("3 4 + .", self.of.executed)

    def test_failed_expectation_stops(self):
        calib = self.c.probe("127.0.0.1")
        with self.assertRaisesRegex(oc.Abort, "expected"):
            self.c.run(self.steps("#! expect ^4$\n1 2 + .\n5 6 + .\n"), calib)
        self.assertNotIn("5 6 + .", self.of.executed)

    def test_range_check(self):
        calib = self.c.probe("127.0.0.1")
        self.c.run(self.steps("#! range 1 5\n1 2 + .\n"), calib)
        with self.assertRaisesRegex(oc.Abort, "from 4 to 9"):
            self.c.run(self.steps("#! range 4 9\n1 2 + .\n5 6 + .\n"), calib)
        self.assertNotIn("5 6 + .", self.of.executed)

    def test_unconfirmed_write_is_not_sent(self):
        calib = self.c.probe("127.0.0.1")
        self.c.confirm = lambda q: False
        with self.assertRaisesRegex(oc.Abort, "not confirmed"):
            self.c.run(self.steps("#! confirm test write\n1 2 l!\n"), calib)
        self.assertEqual(self.of.writes, [])

    def test_pager_is_answered_with_space(self):
        calib = self.c.probe("127.0.0.1")
        resp = self.c.manual("pager-test", calib)
        self.assertIn("line3", resp)
        self.assertIn("several rows", resp)  # multi-row output is flagged in manual mode

    def test_manual_lines_need_calibration(self):
        with self.assertRaisesRegex(oc.Abort, "%probe"):
            self.c.manual("1 2 + .", None)
        self.assertEqual(self.of.executed, [])

    def test_failed_manual_line_is_flagged(self):
        calib = self.c.probe("127.0.0.1")
        self.assertIn("no 'ok'", self.c.manual("nosuchword", calib))


class ProbeAndRunWithRedraw(ProbeAndRun):
    """Same tests with the G5's line-editor redraw sequences."""
    ansi = True


class OkAfterErrors(ConsoleTest):
    """Firmware that prints ok after errors, like the G5."""
    ok_on_error = True

    def test_error_text_stops_script(self):
        calib = self.c.probe("127.0.0.1")
        self.assertTrue(calib.ok_on_error)
        before = len(self.of.executed)
        with self.assertRaisesRegex(oc.Abort, "unknown word"):
            self.c.run(self.steps("nosuchword\n1 2 + .\n"), calib)
        self.assertEqual(self.of.executed[before:], ["", "nosuchword"])

    def test_refuses_without_matching_error_pattern(self):
        calib = self.c.probe("127.0.0.1")
        self.c.error_patterns = []
        with self.assertRaisesRegex(oc.Abort, "%error-pattern"):
            self.c.run(self.steps("1 2 + .\n"), calib)

    def test_multi_row_reply_needs_multiline(self):
        calib = self.c.probe("127.0.0.1")
        with self.assertRaisesRegex(oc.Abort, "several rows"):
            self.c.run(self.steps("1 . cr 2 .\n3 4 + .\n"), calib)
        self.assertNotIn("3 4 + .", self.of.executed)
        self.c.run(self.steps("#! multiline\n#! expect 1\\s+2\n1 . cr 2 .\n"), calib)


class Holder(unittest.TestCase):
    def test_client_detaches_and_reattaches_on_one_telnet_connection(self):
        of = MockOF(ok_on_error=True, ansi=True)
        log = oc.SessionLog(None)
        telnet = oc.TelnetTransport("127.0.0.1", of.port, log, connect_timeout=5)
        tmp = tempfile.TemporaryDirectory()
        sock = Path(tmp.name) / "h.sock"
        stop = threading.Event()
        th = threading.Thread(target=oc.hold, args=(telnet, sock, log, stop, lambda m: None))
        th.start()
        try:
            for _ in range(50):
                if sock.exists():
                    break
                time.sleep(0.02)

            def attach():
                c = oc.Console(oc.UnixTransport(sock, log), log, say=lambda m: None,
                               confirm=lambda q: True, settle=0.05, compile_idle=0.3,
                               response_timeout=3)
                c.start()
                return c

            first = attach()
            calib = first.probe("hold")
            first.t.close()
            time.sleep(0.3)
            second = attach()
            self.assertEqual(second.prompt_line, "0 > ")
            self.assertRegex(second.manual("5 6 + .", calib), r"^ b +ok")
            second.t.close()
        finally:
            stop.set()
            th.join(2)
            telnet.close()
            of.close()
            tmp.cleanup()


class StaleHolder(unittest.TestCase):
    def test_does_not_remove_a_newer_holders_socket(self):
        of = MockOF()
        log = oc.SessionLog(None)
        telnet = oc.TelnetTransport("127.0.0.1", of.port, log, connect_timeout=5)
        tmp = tempfile.TemporaryDirectory()
        sock = Path(tmp.name) / "h.sock"
        stop = threading.Event()
        th = threading.Thread(target=oc.hold, args=(telnet, sock, log, stop, lambda m: None))
        th.start()
        newer = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            for _ in range(50):
                if sock.exists():
                    break
                time.sleep(0.02)
            sock.unlink()
            newer.bind(str(sock))
            stop.set()
            th.join(2)
            self.assertTrue(sock.is_socket())
        finally:
            stop.set()
            newer.close()
            telnet.close()
            of.close()
            tmp.cleanup()


class ScreenModel(unittest.TestCase):
    def test_renders_bytes_captured_from_the_g5(self):
        s = oc.Screen()
        s.feed(b" ok\r\n0 > \r\x1b[4C\x1b[K\r\x1b[4C")
        self.assertEqual((s.line, s.at_end()), ("0 > ", True))
        s.feed(b"\r\x1b[4C\x1b[K  ok\r\n0 > \r\x1b[4C\x1b[K\r\x1b[4C")
        self.assertEqual(s.lines, [" ok", "0 >   ok", "0 > "])
        self.assertEqual((s.col, s.oddities), (4, 0))

    def test_unknown_sequences_are_counted(self):
        s = oc.Screen()
        s.feed(b"a\x07b\x1b[2Jc")
        self.assertEqual((s.line, s.oddities), ("abc", 2))


class Lint(unittest.TestCase):
    def assertLint(self, source, message):
        with self.assertRaisesRegex(oc.LintError, message):
            oc.parse_script(source)

    def test_rejects_unsafe_input(self):
        self.assertLint("1 2 + . \u00e4\n", "not printable ASCII")
        self.assertLint("1\t2\n", "tab")
        self.assertLint("1 " * 40 + "\n", "max 70")
        self.assertLint(": open-def 1\n", "not closed")
        self.assertLint("#! frobnicate\n1\n", "unknown directive")
        self.assertLint("#! expect x\n: d\n1 ;\n", "inside a definition")
        self.assertLint("#! confirm x\n", "no line to apply")

    def test_dangerous_words_and_definitions_need_confirm(self):
        self.assertLint("1 2 l!\n", "confirm")
        self.assertLint(": poke 1 2 l! ;\npoke\n", "line 2: executes poke")
        steps, _ = oc.parse_script(": poke 1 2 l! ;\n#! confirm patch\npoke\n")
        self.assertEqual(steps[1].danger, ["poke"])

    def test_strings_and_comments_are_skipped(self):
        steps, _ = oc.parse_script('." l! in a string" \\ l! in a comment\n( l! ) 1 .\n')
        self.assertEqual([s.danger for s in steps], [[], []])


if __name__ == "__main__":
    unittest.main()
