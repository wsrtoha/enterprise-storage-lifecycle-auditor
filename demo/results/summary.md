# Demonstration results

Each scenario ran the real command once. PASS means the answer matched the expected one.

## Healthy mirror with slow wear

Scenario `healthy`: exit 0, PASS.

| Array | Decision | Margin | Reserve |
|---|---|---|---|
| A01 | MONITOR | 1 | $0.00 |

| Array | Drive | Reasons | Policy days left |
|---|---|---|---|
| A01 | D001 | none | 700 |
| A01 | D002 | none | unknown |

Hardware $0.00, labor $0.00, total $0.00.

## One worn drive and one wearing out soon

Scenario `worn`: exit 1, PASS.

| Array | Decision | Margin | Reserve |
|---|---|---|---|
| A01 | REPLACEMENT_REVIEW | 1 | $650.00 |

| Array | Drive | Reasons | Policy days left |
|---|---|---|---|
| A01 | D001 | WORN | 200 |
| A01 | D002 | SOON | 150 |
| A01 | D003 | none | 700 |

Hardware $500.00, labor $150.00, total $650.00.

## A hot drive with no wear concern

Scenario `hot`: exit 1, PASS.

| Array | Decision | Margin | Reserve |
|---|---|---|---|
| A01 | COOLING_REVIEW | 1 | $0.00 |

| Array | Drive | Reasons | Policy days left |
|---|---|---|---|
| A01 | D001 | HOT | 700 |
| A01 | D002 | none | 700 |

Hardware $0.00, labor $0.00, total $0.00.

## An old sample hides errors and wear

Scenario `stale`: exit 1, PASS.

| Array | Decision | Margin | Reserve |
|---|---|---|---|
| A01 | REFRESH | 1 | $0.00 |

| Array | Drive | Reasons | Policy days left |
|---|---|---|---|
| A01 | D001 | STALE | unknown |
| A01 | D002 | none | 700 |

Hardware $0.00, labor $0.00, total $0.00.

## A failed member next to a worn one

Scenario `degraded`: exit 1, PASS.

| Array | Decision | Margin | Reserve |
|---|---|---|---|
| A01 | DEGRADED | 0 | $650.00 |

| Array | Drive | Reasons | Policy days left |
|---|---|---|---|
| A01 | D001 | FAILED | unknown |
| A01 | D002 | WORN, SOON | 50 |
| A01 | D003 | none | 700 |

Hardware $500.00, labor $150.00, total $650.00.

## More failures than parity covers

Scenario `loss-risk`: exit 1, PASS.

| Array | Decision | Margin | Reserve |
|---|---|---|---|
| A01 | LOSS_RISK | -1 | $650.00 |

| Array | Drive | Reasons | Policy days left |
|---|---|---|---|
| A01 | D001 | FAILED | unknown |
| A01 | D002 | FAILED, STALE | unknown |
| A01 | D003 | none | 700 |

Hardware $500.00, labor $150.00, total $650.00.

## Four arrays with different evidence

Scenario `mixed`: exit 1, PASS.

| Array | Decision | Margin | Reserve |
|---|---|---|---|
| A01 | DEGRADED | 1 | $650.00 |
| A02 | REFRESH | 1 | $325.00 |
| A03 | REPLACEMENT_REVIEW | 1 | $325.00 |
| A04 | MONITOR | 1 | $0.00 |

| Array | Drive | Reasons | Policy days left |
|---|---|---|---|
| A01 | D001 | none | 700 |
| A01 | D002 | WORN, SOON | 100 |
| A01 | D003 | none | 700 |
| A01 | D004 | FAILED | unknown |
| A02 | D006 | none | 700 |
| A02 | D007 | WORN, SOON | 40 |
| A02 | D008 | STALE | unknown |
| A03 | D009 | HOT | 700 |
| A03 | D010 | MEDIA | 700 |
| A04 | D011 | none | 700 |
| A04 | D012 | none | unknown |

Hardware $1000.00, labor $300.00, total $1300.00.

## One impossible reading rejects the whole batch

Scenario `rejected`: exit 2, PASS.

Output: `{"error": "INVALID"}`

## Totals

Scenarios: 8 PASS, 0 FAIL.

## Limits

- Every reading, threshold and price is invented.
- A decision is a prompt for a person to review. It is never permission to remove a drive.
- The reserve covers drives with FAILED, MEDIA, WORN or SOON. Stale online drives have no estimate.
