"""S3: reasons at each threshold, their order, and the remaining policy days checked by a second method."""
import unittest
from fractions import Fraction

from support import audit, drive, first_drive, with_drive


def life_by_search(value):
    """The largest whole number of days that keeps wear at or below 100, found by stepping, not by division."""
    if value["wear"] == 100:
        return 0
    rate = Fraction(value["wear"] - value["prior_wear"], value["day"] - value["prior_day"])
    if rate == 0:
        return None
    days = 0
    while value["wear"] + rate * (days + 1) <= 100:
        days += 1
    return days


class Evidence(unittest.TestCase):
    def reasons(self, **changes):
        return first_drive(with_drive(**changes))["reasons"]

    def test_freshness(self):
        self.assertEqual(self.reasons(day=993), [])
        self.assertEqual(self.reasons(day=992), ["STALE"])

    def test_heat(self):
        self.assertEqual(self.reasons(temp=59), [])
        self.assertEqual(self.reasons(temp=60), ["HOT"])

    def test_wear(self):
        self.assertEqual(self.reasons(wear=89, prior_wear=89), [])
        self.assertEqual(self.reasons(wear=90, prior_wear=90), ["WORN"])

    def test_media_errors(self):
        self.assertEqual(self.reasons(errors=0), [])
        self.assertEqual(self.reasons(errors=1), ["MEDIA"])

    def test_policy_days_at_the_limit(self):
        # 72 points left at 4 points per 10 days is 180 days. 11 days for the same growth from 34 is 181.5.
        self.assertEqual(first_drive(with_drive(prior_day=990, prior_wear=24, wear=28)),
                         {"id": "D001", "life_days": 180, "reasons": ["SOON"]})
        self.assertEqual(first_drive(with_drive(prior_day=989, prior_wear=30, wear=34)),
                         {"id": "D001", "life_days": 181, "reasons": []})

    def test_a_flat_trend_is_unknown_and_full_wear_is_zero(self):
        self.assertIsNone(first_drive(with_drive(wear=99, prior_wear=99))["life_days"])
        self.assertEqual(first_drive(with_drive(wear=100, prior_wear=100)),
                         {"id": "D001", "life_days": 0, "reasons": ["WORN", "SOON"]})
        self.assertEqual(first_drive(with_drive(wear=100, prior_wear=0))["life_days"], 0)
        self.assertEqual(first_drive(with_drive(wear=0, prior_wear=0))["life_days"], None)

    def test_policy_days_match_a_stepwise_search(self):
        for wear in (1, 2, 33, 50, 77, 89, 90, 99, 100):
            for prior_wear in {0, wear // 3, wear // 2, wear - 1, wear}:
                for elapsed in (1, 3, 7, 10, 97):
                    value = drive(1, wear=wear, prior_wear=prior_wear, prior_day=1000 - elapsed)
                    self.assertEqual(audit.life_days(value), life_by_search(value), value)

    def test_the_largest_result_is_an_exact_integer(self):
        value = drive(1, day=1000000, prior_day=0, wear=1, prior_wear=0)
        self.assertEqual(audit.life_days(value), 99000000)

    def test_reason_order(self):
        everything = dict(errors=1, temp=60, wear=95, prior_wear=85)
        self.assertEqual(self.reasons(**everything), ["MEDIA", "HOT", "WORN", "SOON"])
        self.assertEqual(self.reasons(state="failed", day=992, **everything), ["FAILED", "STALE"])

    def test_failed_or_stale_suppresses_the_other_evidence(self):
        for changes, reasons in (({"state": "failed"}, ["FAILED"]), ({"day": 992}, ["STALE"])):
            self.assertEqual(first_drive(with_drive(errors=9, temp=110, wear=100, prior_wear=50, **changes)),
                             {"id": "D001", "life_days": None, "reasons": reasons})


if __name__ == "__main__":
    unittest.main()
