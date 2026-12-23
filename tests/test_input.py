"""S1: the byte limit, strict JSON, streams, and what one run may touch."""
import ast
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from support import AUDIT, INVALID, IO_ERROR, USAGE, audit, batch, encode, run_cli, with_drive

VALID = encode(batch())
AUDITED = r"""
import os, runpy, sys
seen = []
def hook(event, args):
    if event.startswith(("socket.", "subprocess.", "shutil.", "winreg.", "ctypes.")) or event in (
            "os.system", "os.exec", "os.fork", "os.forkpty", "os.posix_spawn", "os.spawn", "os.startfile", "os.putenv",
            "os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.link", "os.symlink", "os.truncate", "os.chmod"):
        seen.append(event)
    elif event == "open":
        mode, flags = (list(args) + [None, None])[1:3]
        write = isinstance(mode, str) and any(c in mode for c in "wax+")
        if write or (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
            seen.append("open for writing")
        elif not str(args[0]).endswith((".py", ".pyc")):
            seen.append("open " + str(args[0]))
sys.argv = [sys.argv[1]]
import json, re, select
sys.addaudithook(hook)
code = 0
try:
    PLANTED
    runpy.run_path(sys.argv[0], run_name="__main__")
except SystemExit as stop:
    code = stop.code
os.write(2, repr(seen).encode())
os._exit(code)
"""


def audited(data, cwd, planted="pass"):
    proc = subprocess.run([sys.executable, "-B", "-I", "-c", AUDITED.replace("PLANTED", planted), str(AUDIT)],
                          input=data, capture_output=True, cwd=cwd, timeout=60)
    return proc.returncode, ast.literal_eval(proc.stderr.decode())


class Bytes(unittest.TestCase):
    def test_65536_bytes_are_accepted_and_65537_are_not(self):
        for size, expected in ((65536, 0), (65537, 2)):
            code, out, err = run_cli(VALID + b" " * (size - len(VALID)))
            self.assertEqual((code, err), (expected, b""), size)
            self.assertEqual(out == INVALID, expected == 2, size)

    def test_overflow_is_refused_while_the_sender_keeps_the_stream_open(self):
        proc = subprocess.Popen([sys.executable, "-B", str(AUDIT)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        try:
            proc.stdin.write(b" " * 65537)
            proc.stdin.flush()
            self.assertEqual(proc.wait(timeout=30), 2)
            self.assertEqual((proc.stdout.read(), proc.stderr.read()), (INVALID, b""))
        finally:
            proc.kill()
            proc.wait()
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                stream.close()

    def test_no_read_asks_past_byte_65537(self):
        asked = []

        def read(fd, count):
            asked.append(count)
            return b" " * min(count, 40000)

        with mock.patch.object(audit.os, "read", read):
            self.assertEqual(len(audit.read_batch()), 65537)
        self.assertEqual(asked, [65537, 25537])

    def test_arguments_are_refused_before_standard_input_is_read(self):
        with mock.patch.object(audit.os, "read", side_effect=AssertionError("read")), \
                mock.patch.object(audit, "write_all") as written:
            for args in (["run"], ["--help"], [""], ["-"]):
                self.assertEqual(audit.main(args), 2)
        self.assertEqual({call.args[0] for call in written.call_args_list}, {USAGE})


class Json(unittest.TestCase):
    def refused(self, raw):
        self.assertEqual(audit.audit(raw), (2, INVALID), raw[:80])

    def swap(self, old, new):
        self.assertIn(old, VALID)
        return VALID.replace(old, new, 1)

    def test_malformed_documents(self):
        for raw in (b"", b" ", b"{", VALID[:-1], VALID + b"x", VALID + b"\x00", VALID + VALID, b"null", b"[]", b"1",
                    b'"x"', b"{}", b"\xff", b"\xef\xbb\xbf" + VALID, VALID.decode().encode("utf-16"),
                    b"'version'", self.swap(b'"version"', b"version"), self.swap(b"}]", b"},]"),
                    self.swap(b", ", b",, "), b"/* c */" + VALID, b"\xc2\xa0" + VALID, b"\x0b" + VALID,
                    self.swap(b'"D001"', b'"D0\x0101"'), self.swap(b'"D001"', b'"D\\q01"'), b"]" * 9, b'"\\'):
            self.refused(raw)

    def test_numbers_must_be_plain_integers(self):
        for token in (b"1.0", b"1e0", b"1E0", b"0.1e1", b"01", b"+1", b"1.", b".1", b"0x1", b"1_0", b"NaN", b"Infinity",
                      b"-Infinity", b"true", b"false", b"null", b'"1"', b"[1]", b"{}", b"-", b"1" * 60000,
                      "\u0661".encode(), "1\u0661".encode(), "\uff11".encode()):
            self.refused(self.swap(b'"version": 1', b'"version": ' + token))

    def test_minus_zero_is_the_integer_zero(self):
        self.assertEqual(audit.audit(self.swap(b'"errors": 0', b'"errors": -0')), audit.audit(VALID))

    def test_non_ascii_text_is_refused_outside_strings_before_decoding(self):
        with self.assertRaises(audit.Invalid):
            audit._check_structure('{"a": \u0661}')
        audit._check_structure('{"\u0661": "\u0661"}')

    def test_a_long_number_is_refused_whatever_the_interpreter_digit_limit(self):
        raw = self.swap(b'"version": 1', b'"version": ' + b"9" * 60000)
        for limit in ("0", "640"):
            self.assertEqual(run_cli(raw, env=dict(os.environ, PYTHONINTMAXSTRDIGITS=limit)), (2, INVALID, b""))

    def test_duplicate_keys_at_every_level(self):
        self.refused(b'{"version": 1, ' + VALID[1:])
        self.refused(self.swap(b'"raid": "R1"', b'"raid": "R1", "raid": "R1"'))
        self.refused(self.swap(b'"temp": 40', b'"temp": 40, "temp": 40'))
        self.refused(self.swap(b'"temp": 40', b'"temp": 40, "t\\u0065mp": 40'))

    def test_an_escaped_spelling_of_a_value_is_the_same_value(self):
        self.assertEqual(audit.audit(self.swap(b'"D001"', b'"\\u0044001"')), audit.audit(VALID))

    def test_nesting_is_bounded_at_eight_containers(self):
        self.assertEqual(audit.parse(b"[" * 8 + b"]" * 8), [[[[[[[[]]]]]]]])
        for raw in (b"[" * 9 + b"]" * 9, b"[" * 65536, b'{"a":' * 9 + b"1" + b"}" * 9):
            with self.assertRaises(audit.Invalid):
                audit.parse(raw)
        self.assertEqual(audit.parse(b'["[[[[[[[[[[", "\\"[[[[[[[[[["]'), ["[" * 10, '"' + "[" * 10])
        self.assertEqual(run_cli(b"[" * 65536), (2, INVALID, b""))

    def test_input_never_reaches_the_output(self):
        for raw in (encode(with_drive(state="SENTINEL")), b'{"SENTINEL": 1}', b"SENTINEL"):
            code, out, err = run_cli(raw)
            self.assertEqual((code, out, err), (2, INVALID, b""))


class Streams(unittest.TestCase):
    def test_a_failed_read_is_an_io_error(self):
        with mock.patch.object(audit.os, "read", side_effect=OSError), mock.patch.object(audit, "write_all") as written:
            self.assertEqual(audit.main([]), 3)
        written.assert_called_once_with(IO_ERROR)

    def test_a_write_only_standard_input_is_an_io_error(self):
        with open(os.devnull, "wb") as handle:
            proc = subprocess.run([sys.executable, "-B", str(AUDIT)], stdin=handle, capture_output=True, timeout=60)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (3, IO_ERROR, b""))

    def test_a_closed_reader_exits_3_without_a_traceback(self):
        for args in ([], ["extra"]):
            read_end, write_end = os.pipe()
            os.close(read_end)
            try:
                proc = subprocess.run([sys.executable, "-B", str(AUDIT), *args], input=VALID, stdout=write_end,
                                      stderr=subprocess.PIPE, timeout=60)
            finally:
                os.close(write_end)
            self.assertEqual((proc.returncode, proc.stderr), (3, b""))

    def test_a_full_device_exits_3(self):
        if not os.path.exists("/dev/full"):
            self.skipTest("no /dev/full on this platform")
        with open("/dev/full", "wb", buffering=0) as full:
            proc = subprocess.run([sys.executable, "-B", str(AUDIT)], input=VALID, stdout=full, stderr=subprocess.PIPE,
                                  timeout=60)
        self.assertEqual((proc.returncode, proc.stderr), (3, b""))

    def test_short_writes_continue_and_a_stalled_write_fails(self):
        sent = []

        def write(fd, data):
            sent.append(bytes(data[:3]))
            return len(sent[-1])

        with mock.patch.object(audit.os, "write", write):
            audit.write_all(b"abcdefgh")
        self.assertEqual(b"".join(sent), b"abcdefgh")
        with mock.patch.object(audit.os, "write", return_value=0), self.assertRaises(OSError):
            audit.write_all(b"x")

    def test_non_blocking_streams_wait(self):
        waits = []
        with mock.patch.object(audit.select, "select", lambda *a: waits.append(a)):
            with mock.patch.object(audit.os, "read", side_effect=[BlockingIOError(), b"ab", b""]):
                self.assertEqual(audit.read_batch(), b"ab")
            with mock.patch.object(audit.os, "write", side_effect=[BlockingIOError(), 2]):
                audit.write_all(b"ab")
        self.assertEqual(waits, [([0], [], []), ([], [1], [])])

    def test_interrupt_during_a_read_exits_130_with_no_output(self):
        if os.name == "nt":
            self.skipTest("SIGINT delivery to a child differs on Windows")
        proc = subprocess.Popen([sys.executable, "-B", str(AUDIT)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        try:
            time.sleep(1.0)
            proc.send_signal(signal.SIGINT)
            out, err = proc.communicate(timeout=30)
        finally:
            proc.kill()
            proc.wait()
        self.assertEqual((proc.returncode, out, err), (130, b"", b""))


class Effects(unittest.TestCase):
    def test_a_run_opens_no_file_starts_nothing_and_leaves_nothing(self):
        for data, expected in ((VALID, 0), (encode(with_drive(state="failed")), 1), (b"{", 2)):
            with tempfile.TemporaryDirectory() as empty:
                self.assertEqual(audited(data, empty), (expected, []))
                self.assertEqual(os.listdir(empty), [])

    def test_the_audit_hook_reports_planted_effects(self):
        planted = "open('x.txt', 'w').close(); open(os.devnull).close(); import socket; socket.socket().close()"
        with tempfile.TemporaryDirectory() as empty:
            _, seen = audited(VALID, empty, planted)
        self.assertIn("open for writing", seen)
        self.assertIn("open " + os.devnull, seen)
        self.assertIn("socket.__new__", seen)

    def test_the_source_imports_only_five_modules_and_reads_no_clock_or_environment(self):
        tree = ast.parse(AUDIT.read_text(encoding="utf-8"))
        imports = {n.name for node in ast.walk(tree) if isinstance(node, ast.Import) for n in node.names}
        self.assertEqual(imports, {"json", "os", "re", "select", "sys"})
        self.assertFalse([node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)])
        used = {node.attr for node in ast.walk(tree)
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os"}
        self.assertEqual(used, {"read", "write"})
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        self.assertFalse(names & {"open", "exec", "eval", "compile", "__import__", "print", "input"})

    def test_output_is_one_sorted_compact_ascii_line(self):
        _, out, _ = run_cli(VALID)
        self.assertEqual(out, json.dumps(json.loads(out), sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n")


if __name__ == "__main__":
    unittest.main()
