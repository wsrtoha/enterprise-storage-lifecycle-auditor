# Demonstration guide

## Run it

From the repository root:

```
python3 -B demo/run_demo.py
python3 -B demo/run_demo.py --output demo-results
```

The second form also writes `results.json` and `summary.md` into a new directory. That path must not exist, contain `..` or pass through a symbolic link. Compare the files with the committed copies:

```
diff -u demo/results/results.json demo-results/results.json
diff -u demo/results/summary.md demo-results/summary.md
```

## Scenarios

| Scenario | What it shows | Exit |
|---|---|---|
| healthy | normal wear and a flat trend, which stays unknown | 0 |
| worn | one drive past 90 percent and one inside 180 policy days | 1 |
| hot | 60 degrees flagged, 59 not, and no reserve | 1 |
| stale | an old sample whose errors, heat and wear are ignored | 1 |
| degraded | a reserve for two drives without a replacement decision | 1 |
| loss-risk | two failures in RAID 5, one of them with an old sample | 1 |
| mixed | four arrays, given out of order, with four decisions | 1 |
| rejected | one reading out of range, so no report for either drive | 2 |

Inputs and expected answers are literal values in `demo/scenarios.json`. The runner never calculates an expected answer.

## Read the result

PASS means that the exit code, the output bytes and the empty standard error all matched. Exit 1 or 2 from a scenario can therefore be a PASS. The runner itself exits 0 when every scenario passes and 1 when any fails.

If a write fails, or you press Ctrl-C while it writes, the runner removes the files it created. It leaves the directory in place when something else has written there.
