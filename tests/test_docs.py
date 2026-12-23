"""S5 and S6: documents, diagram, examples and version agree with the code, and the workflow keeps its limits."""
import ast
import json
import re
import unittest

from support import ROOT, audit, run_cli


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


class Documents(unittest.TestCase):
    def test_the_readme_diagram_is_the_component_file(self):
        blocks = re.findall(r"```mermaid\n(.*?)```", read("README.md"), re.S)
        self.assertEqual(blocks, [read("architecture/components.mmd")])

    def test_the_quick_start_output_and_the_exit_codes_named_beside_it(self):
        expected = {"degraded": 1, "healthy": 0, "mixed": 1}
        self.assertEqual({p.stem for p in (ROOT / "examples").iterdir()}, set(expected))
        for name, code in expected.items():
            got = run_cli((ROOT / "examples" / (name + ".json")).read_bytes())
            self.assertEqual((got[0], got[2]), (code, b""))
            if name == "degraded":
                self.assertIn("```\n" + got[1].decode("ascii") + "```", read("README.md"))
            if name == "mixed":
                self.assertEqual(len({a["decision"] for a in json.loads(got[1])["arrays"]}), 4)

    def test_the_version_is_the_same_everywhere(self):
        self.assertEqual(audit.VERSION, "0.1.0")
        self.assertIn("Version 0.1.0.", read("README.md"))
        self.assertIn("version 0.1.0", read("docs/known-limitations.md"))

    def test_the_policy_table_matches_the_constants(self):
        rows = dict(re.findall(r"^\| ([^|]+) \| ([^|]+) \|$", read("docs/policy-and-assumptions.md"), re.M))
        self.assertEqual(rows["Sample goes stale after"], "%d days" % audit.STALE_AFTER_DAYS)
        self.assertEqual(rows["HOT from"], "%d degrees Celsius" % audit.HOT_CELSIUS)
        self.assertEqual(rows["WORN from"], "%d percent" % audit.WORN_PERCENT)
        self.assertEqual(rows["SOON at or below"], "%d policy days" % audit.SOON_DAYS)
        self.assertEqual(rows["Hardware per replacement"], "$%d.%02d" % divmod(audit.HARDWARE_CENTS, 100))
        self.assertEqual(rows["Labor per replacement"], "$%d.%02d" % divmod(audit.LABOR_CENTS, 100))

    def test_relative_links_and_the_requirements_map_resolve(self):
        for path in [ROOT / "README.md", ROOT / "SECURITY.md", *(ROOT / "docs").glob("*.md")]:
            for link in re.findall(r"\]\(([^)#]+)\)", path.read_text(encoding="utf-8")):
                self.assertTrue((path.parent / link).is_file(), (path.name, link))
        defined = set()
        for path in (ROOT / "tests").glob("test_*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            defined |= {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")}
        text = read("docs/requirements-to-tests.md")
        self.assertEqual(set(re.findall(r"`(test_\w+)`", text)), defined)
        self.assertIn("%d test methods" % len(defined), text)

    def test_the_workflow_is_read_only_and_pinned(self):
        text = read(".github/workflows/ci.yml")
        self.assertIn("permissions:\n  contents: read\n", text)
        self.assertNotIn("write", re.sub(r"#.*", "", text))
        uses = re.findall(r"uses: (\S+)", text)
        self.assertEqual(len(uses), 7)
        for action in uses:
            self.assertRegex(action, r"^actions/[a-z-]+@[0-9a-f]{40}$")
        self.assertEqual(text.count("persist-credentials: false"), text.count("actions/checkout@"))


if __name__ == "__main__":
    unittest.main()
