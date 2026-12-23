"""The frozen acceptance oracle: its exact bytes, then every case through the real command."""
import hashlib
import json
import unittest

from support import ROOT, run_cli

ORACLE = ROOT / "tests" / "oracle" / "acceptance-oracle-v1.0.json"
SHA256 = "ee179cfa90753cf095f173aa4e59d4544eb4be5b2e5e15cbe71fbca7f7e25c92"


class Oracle(unittest.TestCase):
    def test_the_oracle_is_the_frozen_file(self):
        self.assertEqual(hashlib.sha256(ORACLE.read_bytes()).hexdigest(), SHA256)

    def test_every_case_matches_exit_stdout_and_stderr(self):
        cases = json.loads(ORACLE.read_bytes())["cases"]
        self.assertEqual([c["id"] for c in cases], ["T%02d" % n for n in range(1, 50)])
        for case in cases:
            with self.subTest(case["id"]):
                self.assertEqual(run_cli(bytes(case["stdin_bytes"]), case["argv"]),
                                 (case["exit"], case["stdout"].encode("ascii"), case["stderr"].encode("ascii")))


if __name__ == "__main__":
    unittest.main()
