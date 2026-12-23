#!/usr/bin/env python3
"""Run the demonstration scenarios through the real command and compare each answer with the expected one.

Usage:
  python3 -B demo/run_demo.py                     print the Markdown summary
  python3 -B demo/run_demo.py --output NEW_DIR    print it, then write results.json and summary.md into NEW_DIR

Every scenario is one `audit.py` process with its batch on standard input. PASS means that the exit code, the
exact output bytes and an empty standard error matched demo/scenarios.json. The expected answers are literal
values, so exit 1 or 2 is often the correct result.

NEW_DIR must not exist, must not use a .. component and must not pass through a symbolic link. The runner creates
it exclusively. After a failed write, or Ctrl-C during the write, it removes the files it created and the directory
if nothing else is in it. A killed process can leave partial output.

Exit: 0 every scenario passed, 1 a scenario failed, 2 bad usage, unreadable scenarios or a failed write,
130 interrupted.
"""
import contextlib
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT_SECONDS = 60
KEYS = {"id", "title", "input", "expect_exit", "expect"}
LIMITS = [
    "Every reading, threshold and price is invented.",
    "A decision is a prompt for a person to review. It is never permission to remove a drive.",
    "The reserve covers drives with FAILED, MEDIA, WORN or SOON. Stale online drives have no estimate.",
]


class Refused(Exception):
    """The output directory cannot be used."""


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def load_scenarios():
    with open(ROOT / "demo" / "scenarios.json", encoding="utf-8") as handle:
        scenarios = json.load(handle)
    if not isinstance(scenarios, list) or not scenarios or not all(
            isinstance(s, dict) and set(s) == KEYS for s in scenarios):
        raise ValueError("wrong shape")
    return scenarios


def run_scenario(scenario):
    result = {"id": scenario["id"], "title": scenario["title"], "exit": None, "output": None, "check": "FAIL"}
    try:
        proc = subprocess.run([sys.executable, "-B", str(ROOT / "audit.py")], input=encode(scenario["input"]),
                              capture_output=True, timeout=TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return result
    result["exit"] = proc.returncode
    try:
        result["output"] = json.loads(proc.stdout)
    except ValueError:
        pass
    if (proc.returncode, proc.stdout, proc.stderr) == (
            scenario["expect_exit"], encode(scenario["expect"]) + b"\n", b""):
        result["check"] = "PASS"
    return result


def dollars(cents):
    return "$%d.%02d" % divmod(cents, 100)


def tables(output):
    if not isinstance(output, dict) or "arrays" not in output:
        return ["Output: `%s`" % (json.dumps(output, sort_keys=True))]
    lines = ["| Array | Decision | Margin | Reserve |", "|---|---|---|---|"]
    lines += ["| %s | %s | %d | %s |" % (a["id"], a["decision"], a["margin"], dollars(a["reserve_cents"]))
              for a in output["arrays"]]
    lines += ["", "| Array | Drive | Reasons | Policy days left |", "|---|---|---|---|"]
    lines += ["| %s | %s | %s | %s |" % (a["id"], d["id"], ", ".join(d["reasons"]) or "none",
                                         "unknown" if d["life_days"] is None else d["life_days"])
              for a in output["arrays"] for d in a["drives"]]
    return lines + ["", "Hardware %s, labor %s, total %s." % tuple(
        dollars(output[k]) for k in ("hardware_cents", "labor_cents", "total_cents"))]


def summary(results):
    passed = sum(r["check"] == "PASS" for r in results)
    lines = ["# Demonstration results", "",
             "Each scenario ran the real command once. PASS means the answer matched the expected one.", ""]
    for r in results:
        lines += ["## %s" % r["title"], "", "Scenario `%s`: exit %s, %s." % (r["id"], r["exit"], r["check"]), ""]
        lines += tables(r["output"]) + [""]
    lines += ["## Totals", "", "Scenarios: %d PASS, %d FAIL." % (passed, len(results) - passed), "", "## Limits", ""]
    return "\n".join(lines + ["- " + text for text in LIMITS]) + "\n"


def check_target(target):
    """Refuse an existing path, a .. component and any symbolic link among the parent directories."""
    if ".." in Path(target).parts:
        raise Refused("the output path must not use ..")
    if os.path.lexists(target):
        raise Refused("the output directory must not exist yet")
    if any(parent.is_symlink() for parent in Path(os.path.abspath(target)).parents):
        raise Refused("the output path must not pass through a symbolic link")


def remove(target, created):
    """Remove the files this run created, then the directory if it is empty."""
    for path in created:
        with contextlib.suppress(OSError):
            os.unlink(path)
    with contextlib.suppress(OSError):
        os.rmdir(target)


def write_files(target, files, created):
    os.mkdir(target)
    try:
        for name, text in files.items():
            path = os.path.join(target, name)
            with open(path, "x", encoding="ascii", newline="\n") as handle:
                created.append(path)
                handle.write(text)
    except BaseException:
        remove(target, created)
        raise


def publish(target, files):
    """Create target and write every file, or remove what this call created.

    Ctrl-C is held until the write ends. Otherwise it could arrive after a file exists but before it is recorded.
    """
    check_target(target)
    held, created = [], []
    hold = signal.getsignal(signal.SIGINT) is signal.default_int_handler
    if hold:
        signal.signal(signal.SIGINT, lambda number, frame: held.append(number))
    try:
        write_files(target, files, created)
    finally:
        if hold:
            signal.signal(signal.SIGINT, signal.default_int_handler)
    if held:
        remove(target, created)
        raise KeyboardInterrupt


def complain(text):
    """Write one line to standard error. A failure there must not change the exit code."""
    with contextlib.suppress(OSError):
        os.write(2, (text + "\n").encode("ascii"))


def run(args):
    if args and (len(args) != 2 or args[0] != "--output"):
        complain("usage: python3 -B demo/run_demo.py [--output NEW_DIR]")
        return 2
    try:
        if args:
            check_target(args[1])
        scenarios = load_scenarios()
    except Refused as exc:
        complain(str(exc))
        return 2
    except (OSError, ValueError):
        complain("cannot read demo/scenarios.json")
        return 2
    results = [run_scenario(s) for s in scenarios]
    text = summary(results)
    if sys.stdout is None:
        complain("cannot write to standard output")
        return 2
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except OSError:
        # Give the interpreter a working stream to flush at exit.
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        complain("cannot write to standard output")
        return 2
    if args:
        try:
            publish(args[1], {"results.json": json.dumps(results, indent=2, sort_keys=True) + "\n", "summary.md": text})
        except Refused as exc:
            complain(str(exc))
            return 2
        except OSError:
            complain("cannot write the output directory")
            return 2
    return 0 if all(r["check"] == "PASS" for r in results) else 1


def main(args):
    try:
        return run(args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
