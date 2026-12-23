# Policy and assumptions

All thresholds and prices are illustrative. They come from no vendor, standard or measured fleet.

| Constant | Value |
|---|---|
| Sample goes stale after | 7 days |
| HOT from | 60 degrees Celsius |
| WORN from | 90 percent |
| SOON at or below | 180 policy days |
| Hardware per replacement | $250.00 |
| Labor per replacement | $75.00 |

## Why redundancy comes first

A worn drive in a healthy RAID 5 array can be replaced while parity covers the gap. After another member fails, that same worn drive holds data nothing else can rebuild. The decision therefore looks at failed members before it looks at wear. DEGRADED and LOSS_RISK never turn into REPLACEMENT_REVIEW, however worn the remaining drives are.

Margin counts failed members only. It says nothing about whether a rebuild is running or would succeed. A RAID 6 array with one failure is DEGRADED with a margin of 1.

## Why stale evidence comes before wear

An old sample may hide a new problem, so REFRESH outranks every wear and heat reason. Evidence from the fresh drives still appears in the report and still adds to the reserve.

A failed drive with an old sample shows FAILED and STALE. It counts once against the margin and once in the reserve.

## Remaining policy days

The estimate extends the line between two samples to 100 percent wear:

```
floor((100 - wear) * (day - prior_day) / (wear - prior_wear))
```

- The count starts at the day of the sample, which can be up to 7 days before `as_of`.
- Equal wear in both samples gives null. The trend is unknown, not infinite.
- A drive at 100 percent has 0 days, even with a flat trend.
- Wear is a whole percentage, so two close samples give a coarse estimate.

One hundred percent wear is the end of this budget line. It is not a prediction that the drive will fail that day.

## Ties and order

Arrays and drives are sorted by id, so the order of the input does not matter. MEDIA, WORN and SOON share one decision and have no order between them. The report lists every reason instead of choosing one.

## Reserve

The reserve adds one replacement for each drive with FAILED, MEDIA, WORN or SOON. Several reasons on one drive cost the same as one. HOT costs nothing, because a new drive does not fix cooling. A stale online drive has no estimate, so the total for a REFRESH array can be too low.

The model covers replacements suggested by today's readings and a 180-day policy window. It leaves out downtime, energy, spares already on the shelf, price changes and the chance of failure, so it is not a total cost of ownership.
