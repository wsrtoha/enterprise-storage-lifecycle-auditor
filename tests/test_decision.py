"""S4: precedence, redundancy, the reserve, ordering, purity and agreement with a second implementation."""
import concurrent.futures
import copy
import itertools
import json
import random
import unittest

from support import array, audit, batch, drive, encode, report, run_cli

CAUSES = {"FAILED": {"state": "failed"}, "STALE": {"day": 992}, "MEDIA": {"errors": 1},
          "WORN": {"wear": 90, "prior_wear": 90}, "SOON": {"wear": 80, "prior_wear": 30}, "HOT": {"temp": 60}, None: {}}
RANK = {"FAILED": 0, "STALE": 1, "MEDIA": 2, "WORN": 2, "SOON": 2, "HOT": 3, None: 4}
DECISION = ["DEGRADED", "REFRESH", "REPLACEMENT_REVIEW", "COOLING_REVIEW", "MONITOR"]


def fleet(seed):
    """A random valid batch. Values cluster near the thresholds."""
    pick = random.Random(seed)
    numbers = pick.sample(range(1, 1000), 192)
    arrays = []
    for name in pick.sample(range(1, 100), pick.randint(1, 5)):
        raid = pick.choice(["R1", "R5", "R6"])
        drives = []
        for _ in range({"R1": 2, "R5": pick.randint(3, 12), "R6": pick.randint(4, 12)}[raid]):
            day, wear = pick.choice([1000, 993, 992]), pick.choice([0, 20, 80, 89, 90, 100])
            drives.append(drive(numbers.pop(), state=pick.choice(["online"] * 5 + ["failed"]), day=day, wear=wear,
                                temp=pick.choice([20, 59, 60]), errors=pick.choice([0, 0, 0, 1]),
                                prior_day=pick.randint(0, day - 1), prior_wear=pick.randint(0, wear)))
        arrays.append(array(name, raid, drives))
    return batch(*arrays)


def second_opinion(value):
    """The policy written again as a flat table of rules, without using the module under test."""
    rows, flagged = {}, 0
    for item in value["arrays"]:
        drives, spare = {}, {"R1": 1, "R5": 1, "R6": 2}[item["raid"]]
        for d in item["drives"]:
            failed, stale = d["state"] == "failed", d["day"] < value["as_of"] - 7
            quiet, grown = failed or stale, d["wear"] - d["prior_wear"]
            life = None
            if not quiet and (grown or d["wear"] == 100):
                life = 0 if d["wear"] == 100 else divmod((100 - d["wear"]) * (d["day"] - d["prior_day"]), grown)[0]
            table = (("FAILED", failed), ("STALE", stale), ("MEDIA", not quiet and d["errors"] != 0),
                     ("HOT", not quiet and d["temp"] > 59), ("WORN", not quiet and d["wear"] > 89),
                     ("SOON", life is not None and life < 181))
            drives[d["id"]] = ([name for name, hit in table if hit], life)
            spare -= failed
        every = [name for names, _ in drives.values() for name in names]
        costed = sum(names not in ([], ["STALE"], ["HOT"]) for names, _ in drives.values())
        flagged += costed
        decision = next((label for name, label in (
            ("FAILED", "DEGRADED"), ("STALE", "REFRESH"), ("MEDIA", "REPLACEMENT_REVIEW"),
            ("WORN", "REPLACEMENT_REVIEW"), ("SOON", "REPLACEMENT_REVIEW"), ("HOT", "COOLING_REVIEW")) if name in every),
            "MONITOR")
        rows[item["id"]] = {"id": item["id"], "margin": spare, "decision": "LOSS_RISK" if spare < 0 else decision,
                            "reserve_cents": 32500 * costed,
                            "drives": [{"id": k, "reasons": drives[k][0], "life_days": drives[k][1]}
                                       for k in sorted(drives)]}
    return {"arrays": [rows[k] for k in sorted(rows)], "hardware_cents": 25000 * flagged,
            "labor_cents": 7500 * flagged, "total_cents": 32500 * flagged}


class Decisions(unittest.TestCase):
    def only(self, *drives, raid="R5"):
        return report(batch(array(1, raid, list(drives))))["arrays"][0]

    def test_every_pair_of_causes_on_two_drives_in_both_orders(self):
        for one, two in itertools.product(CAUSES, repeat=2):
            result = self.only(drive(1, **CAUSES[one]), drive(2, **CAUSES[two]), drive(3), drive(4), raid="R6")
            self.assertEqual(result["decision"], DECISION[min(RANK[one], RANK[two])], (one, two))

    def test_loss_risk_comes_before_every_other_cause(self):
        for cause in CAUSES:
            result = self.only(drive(1, state="failed"), drive(2, state="failed"), drive(3, **CAUSES[cause]))
            self.assertEqual((result["decision"], result["margin"] < 0), ("LOSS_RISK", True), cause)

    def test_margin_at_and_past_the_parity_of_each_level(self):
        for raid, width, parity in (("R1", 2, 1), ("R5", 3, 1), ("R5", 12, 1), ("R6", 4, 2), ("R6", 12, 2)):
            for failed in range(width + 1):
                result = self.only(*(drive(n, state="failed" if n <= failed else "online")
                                     for n in range(1, width + 1)), raid=raid)
                expected = "MONITOR" if failed == 0 else "DEGRADED" if failed <= parity else "LOSS_RISK"
                self.assertEqual((result["margin"], result["decision"]), (parity - failed, expected))

    def test_a_failed_stale_member_counts_once(self):
        result = self.only(drive(1, state="failed", day=992), drive(2), drive(3))
        self.assertEqual((result["margin"], result["decision"], result["reserve_cents"]), (0, "DEGRADED", 32500))

    def test_several_reasons_on_one_drive_are_charged_once(self):
        result = self.only(drive(1, errors=1, temp=60, wear=95, prior_wear=5), drive(2), drive(3))
        self.assertEqual((len(result["drives"][0]["reasons"]), result["reserve_cents"]), (4, 32500))

    def test_heat_and_a_stale_online_drive_are_not_charged(self):
        result = self.only(drive(1, temp=110), drive(2, day=992, errors=5, wear=100), drive(3))
        self.assertEqual((result["decision"], result["reserve_cents"]), ("REFRESH", 0))

    def test_a_reserve_never_changes_a_degraded_decision(self):
        result = self.only(drive(1, state="failed"), drive(2, wear=99, prior_wear=1), drive(3))
        self.assertEqual((result["decision"], result["margin"], result["reserve_cents"]), ("DEGRADED", 0, 65000))

    def test_random_fleets_match_the_second_implementation_and_their_totals_add_up(self):
        seen = set()
        for seed in range(400):
            value = fleet(seed)
            before = copy.deepcopy(value)
            result = report(value)
            self.assertEqual(result, second_opinion(value), seed)
            self.assertEqual(value, before, "the input was changed")
            self.assertEqual(sum(a["reserve_cents"] for a in result["arrays"]), result["total_cents"])
            self.assertEqual(result["hardware_cents"] + result["labor_cents"], result["total_cents"])
            seen |= {a["decision"] for a in result["arrays"]}
        self.assertEqual(seen, set(DECISION) | {"LOSS_RISK"})

    def test_the_order_of_arrays_members_and_keys_does_not_matter(self):
        for seed in range(20):
            value, pick = fleet(seed), random.Random(seed)
            expected = audit.audit(encode(value))
            for _ in range(5):
                pick.shuffle(value["arrays"])
                for item in value["arrays"]:
                    pick.shuffle(item["drives"])
                self.assertEqual(audit.audit(encode(value)), expected)
            self.assertEqual(audit.audit(json.dumps(value, sort_keys=True, indent=1).encode()), expected)

    def test_exit_0_needs_every_array_on_monitor(self):
        calm, hot = array(1), array(2, drives=[drive(3), drive(4, temp=60)])
        self.assertEqual(run_cli(encode(batch(calm)))[0], 0)
        self.assertEqual(run_cli(encode(batch(calm, hot)))[0], 1)

    def test_concurrent_runs_are_independent(self):
        values = [encode(fleet(seed)) for seed in range(12)]
        expected = [audit.audit(v) + (b"",) for v in values]
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            self.assertEqual(list(pool.map(run_cli, values * 2)), expected * 2)


if __name__ == "__main__":
    unittest.main()
