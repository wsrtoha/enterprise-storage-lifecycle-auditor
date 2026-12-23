"""Offline storage lifecycle auditor for invented drive readings.

Usage: python3 -B audit.py < batch.json

One run reads one JSON batch from standard input and writes one line of JSON to standard output. parse, validate
and analyze are pure functions: they take values, return new values and touch no file, clock or environment.
Only the functions below the "command" line read or write a stream.

Exit: 0 every array is MONITOR, 1 any other valid decision, 2 bad arguments or an invalid batch,
3 a failed stream, 130 interrupted.
"""
import json
import os
import re
import select
import sys

VERSION = "0.1.0"
MAX_BYTES = 65536
MAX_DEPTH = 8

# Illustrative policy. None of these numbers comes from a vendor, a standard or a measured fleet.
STALE_AFTER_DAYS = 7
HOT_CELSIUS = 60
WORN_PERCENT = 90
SOON_DAYS = 180
HARDWARE_CENTS = 25000
LABOR_CENTS = 7500

TOLERANCE = {"R1": 1, "R5": 1, "R6": 2}
WIDTH = {"R1": (2, 2), "R5": (3, 12), "R6": (4, 12)}
REVIEW = {"MEDIA", "WORN", "SOON"}
CANDIDATE = REVIEW | {"FAILED"}
BATCH_KEYS = {"version", "as_of", "arrays"}
ARRAY_KEYS = {"id", "raid", "drives"}
DRIVE_KEYS = {"id", "state", "day", "wear", "temp", "errors", "prior_day", "prior_wear"}
ARRAY_ID = re.compile(r"A(?!00)[0-9]{2}")
DRIVE_ID = re.compile(r"D(?!000)[0-9]{3}")


class Invalid(ValueError):
    """The batch is refused as a whole."""


# ---------------------------------------------------------------- strict JSON

def _check_structure(text):
    """Bound the nesting before the decoder recurses, and refuse any non-ASCII character outside a string."""
    depth, in_string, escaped = 0, False, False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise Invalid("nesting")
        elif char in "]}":
            depth -= 1
        elif char > "\x7f":
            raise Invalid("token")


def _object(pairs):
    # Keys arrive decoded, so an escaped spelling of a key counts as the same key.
    value = dict(pairs)
    if len(value) != len(pairs):
        raise Invalid("duplicate key")
    return value


def _refuse(token):
    raise Invalid("number")


def parse(raw):
    """Decode one strict JSON document from bytes. Raise Invalid for anything else."""
    if len(raw) > MAX_BYTES:
        raise Invalid("size")
    try:
        text = raw.decode("utf-8")
        _check_structure(text)
        return json.loads(text, object_pairs_hook=_object, parse_float=_refuse, parse_constant=_refuse)
    except Invalid:
        raise
    except ValueError:
        raise Invalid("json") from None


# ---------------------------------------------------------------- schema

def _fields(value, keys):
    if type(value) is not dict or set(value) != keys:
        raise Invalid("fields")


def _whole(value, low, high):
    # bool is a subclass of int, so the exact type is compared.
    if type(value) is not int or not low <= value <= high:
        raise Invalid("integer")


def _name(value, pattern, seen):
    if type(value) is not str or not pattern.fullmatch(value) or value in seen:
        raise Invalid("id")
    seen.add(value)


def _choice(value, allowed):
    if type(value) is not str or value not in allowed:
        raise Invalid("choice")


def _items(value, low, high):
    if type(value) is not list or not low <= len(value) <= high:
        raise Invalid("items")


def validate(batch):
    """Raise Invalid unless the decoded batch matches the schema exactly. Drive ids are unique across arrays."""
    _fields(batch, BATCH_KEYS)
    _whole(batch["version"], 1, 1)
    _whole(batch["as_of"], 1, 1000000)
    _items(batch["arrays"], 1, 16)
    arrays, drives = set(), set()
    for array in batch["arrays"]:
        _fields(array, ARRAY_KEYS)
        _name(array["id"], ARRAY_ID, arrays)
        _choice(array["raid"], WIDTH)
        _items(array["drives"], *WIDTH[array["raid"]])
        for drive in array["drives"]:
            _fields(drive, DRIVE_KEYS)
            _name(drive["id"], DRIVE_ID, drives)
            _choice(drive["state"], ("online", "failed"))
            _whole(drive["day"], 1, batch["as_of"])
            _whole(drive["wear"], 0, 100)
            _whole(drive["temp"], 0, 110)
            _whole(drive["errors"], 0, 1000000)
            _whole(drive["prior_day"], 0, drive["day"] - 1)
            _whole(drive["prior_wear"], 0, drive["wear"])


# ---------------------------------------------------------------- analysis

def life_days(drive):
    """Whole policy days from the sample to 100 percent wear. None when the trend is flat, because it is unknown."""
    if drive["wear"] == 100:
        return 0
    growth = drive["wear"] - drive["prior_wear"]
    if growth == 0:
        return None
    return (100 - drive["wear"]) * (drive["day"] - drive["prior_day"]) // growth


def assess_drive(drive, as_of):
    """Return the reasons for one drive in their fixed order, and its remaining policy days."""
    reasons = []
    if drive["state"] == "failed":
        reasons.append("FAILED")
    if as_of - drive["day"] > STALE_AFTER_DAYS:
        reasons.append("STALE")
    if reasons:
        # A failed member or an old sample says nothing reliable about wear, heat or errors.
        return {"id": drive["id"], "life_days": None, "reasons": reasons}
    life = life_days(drive)
    if drive["errors"] > 0:
        reasons.append("MEDIA")
    if drive["temp"] >= HOT_CELSIUS:
        reasons.append("HOT")
    if drive["wear"] >= WORN_PERCENT:
        reasons.append("WORN")
    if life is not None and life <= SOON_DAYS:
        reasons.append("SOON")
    return {"id": drive["id"], "life_days": life, "reasons": reasons}


def decide(margin, reasons):
    """Return the first decision that applies. Redundancy comes before evidence, and evidence before wear."""
    if margin < 0:
        return "LOSS_RISK"
    if "FAILED" in reasons:
        return "DEGRADED"
    if "STALE" in reasons:
        return "REFRESH"
    if reasons & REVIEW:
        return "REPLACEMENT_REVIEW"
    if "HOT" in reasons:
        return "COOLING_REVIEW"
    return "MONITOR"


def analyze(batch):
    """Return the report for a validated batch. The batch is not changed."""
    arrays, candidates = [], 0
    for array in sorted(batch["arrays"], key=lambda item: item["id"]):
        drives = [assess_drive(d, batch["as_of"]) for d in sorted(array["drives"], key=lambda item: item["id"])]
        margin = TOLERANCE[array["raid"]] - sum("FAILED" in d["reasons"] for d in drives)
        count = sum(bool(CANDIDATE.intersection(d["reasons"])) for d in drives)
        candidates += count
        arrays.append({"id": array["id"], "margin": margin,
                       "decision": decide(margin, {r for d in drives for r in d["reasons"]}), "drives": drives,
                       "reserve_cents": count * (HARDWARE_CENTS + LABOR_CENTS)})
    return {"arrays": arrays, "hardware_cents": candidates * HARDWARE_CENTS, "labor_cents": candidates * LABOR_CENTS,
            "total_cents": candidates * (HARDWARE_CENTS + LABOR_CENTS)}


def render(value):
    """One line of ASCII JSON with sorted keys and no spaces."""
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def audit(raw):
    """Return (exit code, output bytes) for the bytes of one batch."""
    try:
        batch = parse(raw)
        validate(batch)
    except Invalid:
        return 2, render({"error": "INVALID"})
    report = analyze(batch)
    return int(any(a["decision"] != "MONITOR" for a in report["arrays"])), render(report)


# ---------------------------------------------------------------- command

def read_batch():
    """Read to end of file, or stop at the first byte over the limit without waiting for the rest."""
    data = b""
    while len(data) <= MAX_BYTES:
        try:
            chunk = os.read(0, MAX_BYTES + 1 - len(data))
        except BlockingIOError:
            select.select([0], [], [])
            continue
        if not chunk:
            break
        data += chunk
    return data


def write_all(data):
    """Write every byte to standard output, waiting when a non-blocking stream is full."""
    while data:
        try:
            sent = os.write(1, data)
        except BlockingIOError:
            select.select([], [1], [])
            continue
        if sent <= 0:
            raise OSError("no progress")
        data = data[sent:]


def main(args):
    try:
        try:
            code, output = (2, render({"error": "USAGE"})) if args else audit(read_batch())
        except OSError:
            code, output = 3, render({"error": "IO_ERROR"})
        try:
            write_all(output)
        except OSError:
            # Standard output itself failed. A second message could only land after a partial first one.
            return 3
        return code
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
