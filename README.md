# Storage lifecycle auditor

A RAID 5 array has one failed drive, and another member is at 95 percent wear. Budgeting for two replacements makes sense. Pulling the worn drive now would lose the array. This offline Python lab keeps those two answers apart: it reports the money to set aside and, separately, how much redundancy is left.

Version 0.1.0. Every reading, threshold and price is invented. The tool reads one JSON batch and prints one line. It never contacts a drive, reads SMART data (the health counters a drive reports), predicts a failure or recommends pulling a member.

## Quick start

Python 3.11 to 3.13, no packages to install. From the repository root in a POSIX shell or `cmd`:

```
python3 -B audit.py < examples/degraded.json
```

Output, exit code 1:

```
{"arrays":[{"decision":"DEGRADED","drives":[{"id":"D001","life_days":null,"reasons":["FAILED"]},{"id":"D002","life_days":50,"reasons":["WORN","SOON"]},{"id":"D003","life_days":700,"reasons":[]}],"id":"A01","margin":0,"reserve_cents":65000}],"hardware_cents":50000,"labor_cents":15000,"total_cents":65000}
```

Drive D001 failed, so the array has no redundancy left and the decision is DEGRADED. D002 is worn, yet the decision does not change to a replacement review. The reserve covers both drives: two at $325.00, or $650.00.

Exit code 1 is a normal answer. It means at least one array needs a person to look at it. `examples/healthy.json` gives exit 0, and `examples/mixed.json` shows four arrays with four different decisions.

## Decisions

The first line that applies wins. RAID keeps enough redundancy to survive one failed drive at levels 1 and 5, and two at level 6. Margin is the number of further failures the RAID level tolerates: one minus the failed drives for R1 and R5, two minus the failed drives for R6.

| Decision | When | What to look at |
|---|---|---|
| LOSS_RISK | margin below zero | more drives failed than the level tolerates |
| DEGRADED | any failed drive | redundancy before anything else |
| REFRESH | any sample more than 7 days old | collect new readings, because the old ones are ignored |
| REPLACEMENT_REVIEW | any MEDIA, WORN or SOON | plan a replacement with a person |
| COOLING_REVIEW | any HOT | airflow or load, not a new drive |
| MONITOR | none of the above | nothing flagged by this policy |

Each drive lists its own reasons, in this order:

| Reason | When |
|---|---|
| FAILED | the state is `failed` |
| STALE | the sample is more than 7 days old |
| MEDIA | at least one pending media error |
| HOT | 60 degrees Celsius or more |
| WORN | 90 percent wear or more |
| SOON | 180 policy days or fewer until 100 percent wear |

FAILED and STALE hide the other four, because those readings can no longer be trusted. `life_days` is null whenever it is unknown, including for a flat trend below 100 percent wear.

## Input

One JSON object of at most 65536 bytes, with exactly these fields. All limits are inclusive.

| Field | Value |
|---|---|
| `version` | 1 |
| `as_of` | the day of the audit, 1 to 1000000 |
| `arrays` | 1 to 16 arrays |
| array `id` | `A01` to `A99`, unique |
| array `raid` | `R1` with 2 drives, `R5` with 3 to 12, `R6` with 4 to 12 |
| drive `id` | `D001` to `D999`, unique across all arrays |
| drive `state` | `online` or `failed` |
| drive `day` | the day of the sample, 1 to `as_of` |
| drive `wear` | percent used, 0 to 100 |
| drive `temp` | degrees Celsius, 0 to 110 |
| drive `errors` | pending media errors, 0 to 1000000 |
| drive `prior_day` | the day of the earlier sample, 0 to `day` minus 1 |
| drive `prior_wear` | wear at the earlier sample, 0 to `wear` |

Numbers are plain integers. A duplicate key, an extra field, a decimal point or one bad reading rejects the whole batch, and the message never repeats the input.

## Exit codes

| Exit | Output |
|---|---|
| 0 | the report, with every array on MONITOR |
| 1 | the report, with any other decision |
| 2 | `{"error":"INVALID"}`, or `{"error":"USAGE"}` if any argument was given |
| 3 | `{"error":"IO_ERROR"}` if standard input failed. If standard output failed, do not rely on any output |
| 130 | nothing, after Ctrl-C |

## Architecture

```mermaid
flowchart LR
    stdin["one JSON batch, at most 65536 bytes"] --> read["audit.py: read to end of file or the first byte over the limit"]
    args["any argument"] --> usage["USAGE, exit 2, input not read"]
    read --> parse["parse: strict JSON, plain integers, 8 levels"]
    parse --> validate["validate: exact fields, ranges and unique ids"]
    parse -->|refused| invalid["INVALID, exit 2, whole batch"]
    validate -->|refused| invalid
    validate --> drives["assess each drive: ordered reasons and policy days"]
    drives --> arrays["decide each array: margin first, then evidence, wear and heat"]
    arrays --> reserve["reserve one replacement per drive with FAILED, MEDIA, WORN or SOON"]
    reserve --> out["one sorted JSON line, exit 0 or 1"]
    read -.->|stream failure| io["IO_ERROR, exit 3"]
```

`parse`, `validate` and `analyze` in `audit.py` are pure functions. They can be imported and tested without a process. The reasoning behind the thresholds, the order of decisions and the cost model is in [docs/policy-and-assumptions.md](docs/policy-and-assumptions.md).

## Demonstration

```
python3 -B demo/run_demo.py
```

Eight scenarios run through the real command and are compared with literal expected answers. The committed output is in [demo/results/summary.md](demo/results/summary.md), and [docs/demo-guide.md](docs/demo-guide.md) explains how to reproduce it.

## Testing

```
python3 -B -W always::ResourceWarning -m unittest discover -s tests
python3 tests/privacy_scan.py
```

The suite includes 49 frozen acceptance cases and a second implementation of the policy that must agree on 400 random fleets. [docs/requirements-to-tests.md](docs/requirements-to-tests.md) maps each requirement to its tests. Run `python3 tests/privacy_scan.py --self-test` on Linux, because it checks Unix permissions and named pipes. The credential gate needs `detect-secrets` 1.5.0: `python3 tests/credential_gate.py`, then the same with `--unfiltered`.

## Provenance

This is personal work with invented data. The implementation is AI-assisted: an AI model wrote the code, tests and documents from a written specification, and the author directed the work. No real storage system, drive export or vendor formula was used. [docs/review-history.md](docs/review-history.md) records what was checked, and [docs/known-limitations.md](docs/known-limitations.md) lists what the tool cannot tell you.

## License

Apache License 2.0. See `LICENSE`.
