"""S5: the demonstrations, reproduced twice, and the runner's handling of paths, failures and interruption."""
import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from support import ROOT, audit, load

RUNNER = ROOT / "demo" / "run_demo.py"
demo = load("run_demo_under_test", RUNNER)
FILES = {"results.json": "{}\n", "summary.md": "x\n"}


def run_demo(*args, **options):
    return subprocess.run([sys.executable, "-B", str(RUNNER), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=300, **options)


def quiet(args):
    out, notes = io.StringIO(), []
    with contextlib.redirect_stdout(out), mock.patch.object(demo, "complain", notes.append):
        return demo.main(args), out.getvalue(), notes


class Workspace(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.base = os.path.realpath(holder.name)
        self.target = os.path.join(self.base, "out")


class Results(Workspace):
    def test_two_runs_equal_each_other_and_the_committed_files(self):
        for name in ("one", "two"):
            proc = run_demo("--output", os.path.join(self.base, name))
            self.assertEqual((proc.returncode, proc.stderr), (0, b""))
            self.assertEqual(sorted(os.listdir(os.path.join(self.base, name))), sorted(FILES))
            for file in FILES:
                with open(os.path.join(self.base, name, file), "rb") as handle:
                    self.assertEqual(handle.read(), (ROOT / "demo" / "results" / file).read_bytes(), file)
        self.assertEqual(sorted(os.listdir(self.base)), ["one", "two"])

    def test_the_scenarios_cover_every_decision_and_reason(self):
        scenarios = {s["id"]: s for s in demo.load_scenarios()}
        self.assertEqual(list(scenarios), ["healthy", "worn", "hot", "stale", "degraded", "loss-risk", "mixed", "rejected"])
        arrays = [a for s in scenarios.values() for a in s["expect"].get("arrays", [])]
        self.assertEqual({a["decision"] for a in arrays}, {"LOSS_RISK", "DEGRADED", "REFRESH", "REPLACEMENT_REVIEW",
                                                           "COOLING_REVIEW", "MONITOR"})
        self.assertEqual({r for a in arrays for d in a["drives"] for r in d["reasons"]},
                         {"FAILED", "STALE", "MEDIA", "HOT", "WORN", "SOON"})
        for scenario in scenarios.values():
            self.assertEqual(audit.audit(demo.encode(scenario["input"])),
                             (scenario["expect_exit"], demo.encode(scenario["expect"]) + b"\n"))

    def test_a_wrong_answer_fails_and_exits_1(self):
        good = demo.load_scenarios()[0]
        self.assertEqual(demo.run_scenario(dict(good, expect={"arrays": []}))["check"], "FAIL")
        noisy = subprocess.CompletedProcess([], 0, demo.encode(good["expect"]) + b"\n", b"warning")
        with mock.patch.object(demo.subprocess, "run", return_value=noisy):
            self.assertEqual(demo.run_scenario(good)["check"], "FAIL")
        scenario = dict(good, expect_exit=1)
        self.assertEqual(demo.run_scenario(scenario)["check"], "FAIL")
        with mock.patch.object(demo, "load_scenarios", return_value=[scenario]):
            code, out, _ = quiet([])
        self.assertEqual(code, 1)
        self.assertIn("Scenarios: 0 PASS, 1 FAIL.", out)

    def test_a_timeout_or_a_process_that_cannot_start_is_a_failed_scenario(self):
        for error in (subprocess.TimeoutExpired("x", 1), OSError()):
            with mock.patch.object(demo.subprocess, "run", side_effect=error) as started:
                result = demo.run_scenario(demo.load_scenarios()[0])
            self.assertEqual(started.call_args.kwargs["timeout"], demo.TIMEOUT_SECONDS)
            self.assertEqual((result["check"], result["exit"]), ("FAIL", None))
            self.assertIn("FAIL", demo.summary([result]))


class Output(Workspace):
    def test_an_existing_path_is_refused_and_unchanged(self):
        os.mkdir(self.target)
        sentinel = os.path.join(self.target, "results.json")
        with open(sentinel, "wb") as handle:
            handle.write(b"keep")
        for path in (self.target, sentinel):
            with mock.patch.object(demo, "run_scenario", side_effect=AssertionError("ran")):
                code, _, err = quiet(["--output", path])
            self.assertEqual((code, err), (2, ["the output directory must not exist yet"]))
        with open(sentinel, "rb") as handle:
            self.assertEqual(handle.read(), b"keep")
        self.assertEqual(os.listdir(self.target), ["results.json"])

    def test_a_directory_that_appears_during_the_run_is_not_touched(self):
        def appear(target):
            os.mkdir(target)
        with mock.patch.object(demo, "check_target", appear), self.assertRaises(FileExistsError):
            demo.publish(self.target, FILES)
        self.assertEqual(os.listdir(self.target), [])

    def test_parent_components_and_links_are_refused(self):
        with self.assertRaises(demo.Refused):
            demo.check_target(os.path.join(self.base, "x", "..", "out"))
        link = os.path.join(self.base, "link")
        try:
            os.symlink(self.base, link, target_is_directory=True)
        except OSError:
            self.skipTest("symbolic links are not available to this account")
        os.mkdir(os.path.join(self.base, "deep"))
        for path in (os.path.join(link, "out"), os.path.join(link, "deep", "out")):
            with self.assertRaises(demo.Refused):
                demo.check_target(path)
        dangling = os.path.join(self.base, "dangling")
        os.symlink(os.path.join(self.base, "absent"), dangling)
        with self.assertRaises(demo.Refused):
            demo.check_target(dangling)

    def test_a_file_that_appears_in_the_new_directory_is_kept(self):
        real = os.mkdir

        def mkdir(path):
            real(path)
            with open(os.path.join(path, "results.json"), "w") as handle:
                handle.write("keep")
        with mock.patch.object(demo.os, "mkdir", mkdir), self.assertRaises(FileExistsError):
            demo.publish(self.target, FILES)
        with open(os.path.join(self.target, "results.json")) as handle:
            self.assertEqual(handle.read(), "keep")

    def test_a_partly_written_file_is_removed(self):
        with self.assertRaises(UnicodeEncodeError):
            demo.publish(self.target, {"results.json": "ok\n", "summary.md": "x\u0661"})
        self.assertEqual(os.listdir(self.base), [])

    def test_ctrl_c_at_any_system_call_leaves_nothing_behind(self):
        real_mkdir, real_open = os.mkdir, open

        def mkdir(path):
            real_mkdir(path)
            signal.raise_signal(signal.SIGINT)

        def opened(path, *args, **kwargs):
            handle = real_open(path, *args, **kwargs)
            try:
                signal.raise_signal(signal.SIGINT)
            except KeyboardInterrupt:
                handle.close()
                raise
            return handle
        for patch in (mock.patch.object(demo.os, "mkdir", mkdir), mock.patch("builtins.open", opened)):
            before = signal.getsignal(signal.SIGINT)
            with patch, self.assertRaises(KeyboardInterrupt):
                demo.publish(self.target, FILES)
            self.assertEqual(os.listdir(self.base), [])
            self.assertIs(signal.getsignal(signal.SIGINT), before)

    def test_a_failure_or_interrupt_removes_only_owned_files(self):
        real = open
        for error in (OSError, KeyboardInterrupt):
            def fail(path, *args, **kwargs):
                if str(path).endswith("summary.md"):
                    raise error()
                return real(path, *args, **kwargs)
            with mock.patch("builtins.open", fail), self.assertRaises(error):
                demo.publish(self.target, FILES)
            self.assertEqual(os.listdir(self.base), [])

    def test_cleanup_keeps_a_file_it_did_not_create(self):
        real = open

        def fail(path, *args, **kwargs):
            if str(path).endswith("summary.md"):
                with real(os.path.join(self.target, "other"), "w") as handle:
                    handle.write("keep")
                raise OSError()
            return real(path, *args, **kwargs)
        with mock.patch("builtins.open", fail), self.assertRaises(OSError):
            demo.publish(self.target, FILES)
        self.assertEqual(os.listdir(self.target), ["other"])

    def test_exit_codes_for_usage_bad_scenarios_write_failure_and_interrupt(self):
        self.assertEqual(quiet(["--output"])[0], 2)
        self.assertEqual(quiet(["x", "y"])[0], 2)
        for error in (OSError, ValueError):
            with mock.patch.object(demo, "load_scenarios", side_effect=error):
                self.assertEqual(quiet([])[0], 2)
        for error in (OSError, demo.Refused("late")):
            with mock.patch.object(demo, "publish", side_effect=error), \
                    mock.patch.object(demo, "load_scenarios", return_value=demo.load_scenarios()[:1]):
                self.assertEqual(quiet(["--output", self.target])[0], 2)
        with mock.patch.object(demo, "run_scenario", side_effect=KeyboardInterrupt):
            self.assertEqual(quiet(["--output", self.target]), (130, "", []))
        self.assertEqual(os.listdir(self.base), [])

    def test_a_full_device_exits_2_and_creates_no_directory(self):
        if not os.path.exists("/dev/full"):
            self.skipTest("no /dev/full on this platform")
        with open("/dev/full", "wb", buffering=0) as full:
            proc = subprocess.run([sys.executable, "-B", str(RUNNER), "--output", self.target], stdout=full,
                                  stderr=subprocess.PIPE, timeout=300)
            self.assertEqual((proc.returncode, proc.stderr), (2, b"cannot write to standard output\n"))
            self.assertEqual(os.listdir(self.base), [])
            proc = subprocess.run([sys.executable, "-B", str(RUNNER), "x"], stdout=subprocess.PIPE, stderr=full,
                                  timeout=300)
            self.assertEqual((proc.returncode, proc.stdout), (2, b""))

    def test_a_missing_standard_output_exits_2(self):
        with mock.patch.object(demo.sys, "stdout", None), mock.patch.object(demo, "complain") as note, \
                mock.patch.object(demo, "load_scenarios", return_value=demo.load_scenarios()[:1]):
            self.assertEqual(demo.main(["--output", self.target]), 2)
        note.assert_called_once_with("cannot write to standard output")
        self.assertEqual(os.listdir(self.base), [])


if __name__ == "__main__":
    unittest.main()
