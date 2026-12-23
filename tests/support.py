"""Shared helpers: the module under test, small batch builders and a runner for the real command."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDIT = ROOT / "audit.py"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


audit = load("audit_under_test", AUDIT)
INVALID = b'{"error":"INVALID"}\n'
USAGE = b'{"error":"USAGE"}\n'
IO_ERROR = b'{"error":"IO_ERROR"}\n'


def drive(number=1, **changes):
    value = {"id": "D%03d" % number, "state": "online", "day": 1000, "wear": 20, "temp": 40, "errors": 0,
             "prior_day": 900, "prior_wear": 20}
    value.update(changes)
    return value


def array(number=1, raid="R1", drives=None):
    return {"id": "A%02d" % number, "raid": raid, "drives": drives or [drive(1), drive(2)]}


def batch(*arrays, **changes):
    value = {"version": 1, "as_of": 1000, "arrays": list(arrays) or [array()]}
    value.update(changes)
    return value


def with_drive(**changes):
    """A valid mirror whose first drive has the given changes."""
    return batch(array(1, "R1", [drive(1, **changes), drive(2)]))


def encode(value):
    return json.dumps(value).encode("utf-8")


def report(value):
    """The analysis of a batch that must be valid."""
    audit.validate(value)
    return audit.analyze(value)


def first_drive(value):
    return report(value)["arrays"][0]["drives"][0]


def run_cli(data=b"", args=(), **options):
    proc = subprocess.run([sys.executable, "-B", str(AUDIT), *args], input=data, capture_output=True, timeout=60,
                          **options)
    return proc.returncode, proc.stdout, proc.stderr
