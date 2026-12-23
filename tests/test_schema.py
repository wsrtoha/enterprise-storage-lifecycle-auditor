"""S2: every field at and past each limit, exact field sets, widths, ids and the largest batch."""
import copy
import unittest

from support import array, audit, batch, drive, encode, run_cli, with_drive

LIMITS = {"day": (901, 1000), "wear": (20, 100), "temp": (0, 110), "errors": (0, 1000000), "prior_day": (0, 999),
          "prior_wear": (0, 20)}


class Schema(unittest.TestCase):
    def ok(self, value):
        audit.validate(value)

    def bad(self, value, note=None):
        with self.assertRaises(audit.Invalid, msg=note):
            audit.validate(value)

    def test_integer_fields_at_and_past_their_limits(self):
        for field, (low, high) in LIMITS.items():
            for value in (low, high):
                self.ok(with_drive(**{field: value}))
            for value in (low - 1, high + 1):
                self.bad(with_drive(**{field: value}), (field, value))

    def test_absolute_lower_limits(self):
        self.ok(with_drive(day=1, prior_day=0))
        self.bad(with_drive(day=0, prior_day=0))
        self.bad(with_drive(day=1, prior_day=-1))
        self.ok(with_drive(wear=0, prior_wear=0))
        self.bad(with_drive(wear=-1, prior_wear=-1))

    def test_time_and_wear_cannot_run_backwards(self):
        self.bad(with_drive(day=1001), "a sample from the future")
        self.bad(with_drive(day=900, prior_day=900), "no elapsed time")
        self.bad(with_drive(day=900, prior_day=901), "reversed time")
        self.bad(with_drive(wear=19, prior_wear=20), "falling wear")

    def test_as_of_and_version(self):
        old = drive(1, day=1, prior_day=0), drive(2, day=1, prior_day=0)
        for value in (1, 1000000):
            self.ok(batch(array(1, "R1", list(old)), as_of=value))
        for value in (0, -1, 1000001):
            self.bad(batch(array(1, "R1", list(old)), as_of=value))
        for value in (0, 2, "1", True, None):
            self.bad(batch(version=value))

    def test_wrong_types_in_every_field(self):
        wrong = [None, True, False, 1.0, "1", "", [], {}, [1]]
        for field in drive():
            for value in wrong:
                self.bad(with_drive(**{field: value}), (field, value))
        for field in array():
            for value in wrong + [1]:
                self.bad(batch(dict(array(), **{field: value})), (field, value))
        for field in batch():
            for value in wrong:
                self.bad(batch(**{field: value}), (field, value))
        for value in wrong + [1]:
            self.bad(value)
            self.bad(batch(arrays=[value]))
            self.bad(batch(array(1, "R1", [value, drive(2)])))

    def test_missing_and_extra_fields_at_every_level(self):
        places = (lambda b: b, lambda b: b["arrays"][0], lambda b: b["arrays"][0]["drives"][1])
        for place in places:
            for field in list(place(batch())):
                value = copy.deepcopy(batch())
                del place(value)[field]
                self.bad(value, field)
            value = copy.deepcopy(batch())
            place(value)["note"] = 1
            self.bad(value)

    def test_every_width_of_every_level(self):
        allowed = {"R1": {2}, "R5": set(range(3, 13)), "R6": set(range(4, 13))}
        for raid, widths in allowed.items():
            for width in range(1, 15):
                value = batch(array(1, raid, [drive(n) for n in range(1, width + 1)]))
                (self.ok if width in widths else self.bad)(value)
            self.bad(batch(dict(array(1, raid), drives=[])))
        for raid in ("R0", "R10", "r5", "R5 ", "5", "RAID5"):
            self.bad(batch(array(1, raid, [drive(n) for n in range(1, 5)])), raid)

    def test_ids(self):
        for value in ("D001", "D010", "D999"):
            self.ok(with_drive(id=value))
        for value in ("D000", "D1", "D01", "D0001", "D1000", "d001", "X001", "D01a", " D001", "D001 ", "D001\n", "\nD001",
                      "D00\u0661", "D\uff10\uff10\uff11", "D-01", "D+01", "D002"):
            self.bad(with_drive(id=value), repr(value))
        for value in ("A01", "A10", "A99"):
            self.ok(batch(dict(array(), id=value)))
        for value in ("A00", "A1", "A001", "A100", "a01", "B01", "A01\n", "A0\u0661", "A 1"):
            self.bad(batch(dict(array(), id=value)), repr(value))

    def test_states(self):
        self.ok(with_drive(state="failed"))
        for value in ("FAILED", "Online", "offline", "online ", "online\n", "rebuilding"):
            self.bad(with_drive(state=value), value)

    def test_duplicate_ids_alone(self):
        self.ok(batch(array(1), array(2, drives=[drive(3), drive(4)])))
        self.bad(batch(array(1), array(1, drives=[drive(3), drive(4)])), "array id")
        self.bad(batch(array(1, drives=[drive(1), drive(1)])), "drive id in one array")
        self.bad(batch(array(1), array(2, drives=[drive(3), drive(1)])), "drive id across arrays")

    def test_the_largest_batch_fits_and_one_more_array_does_not(self):
        def fleet(count):
            return batch(*(array(a + 1, "R6", [
                drive(12 * a + d, day=999993, wear=100, temp=110, errors=1000000, prior_day=999992, prior_wear=99)
                for d in range(1, 13)]) for a in range(count)), as_of=1000000)
        raw = encode(fleet(16))
        self.assertLess(len(raw), audit.MAX_BYTES)
        code, out, err = run_cli(raw)
        self.assertEqual((code, out.count(b'"life_days":0'), err), (1, 192, b""))
        self.bad(fleet(17))
        self.bad(batch(arrays=[]))

    def test_one_bad_drive_rejects_the_whole_batch(self):
        value = batch(array(1), array(2, drives=[drive(3), drive(4, temp=111)]))
        self.assertEqual(run_cli(encode(value)), (2, b'{"error":"INVALID"}\n', b""))


if __name__ == "__main__":
    unittest.main()
