"""Regression tests for defects that break dependency-driven collaboration."""

import copy
import json
import unittest
from pathlib import Path

from check_team_plan import validate

ROOT = Path(__file__).resolve().parents[1]


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.tasks = json.loads(
            (ROOT / "docs/development/tasks.json").read_text("utf8")
        )["tasks"]
        self.ops = json.loads((ROOT / "docs/api/catalog.json").read_text("utf8"))[
            "operations"
        ]
        self.spec = json.loads((ROOT / "docs/api/openapi.json").read_text("utf8"))

    def test_current_plan(self):
        self.assertEqual(validate(self.tasks, self.ops, self.spec), [])

    def test_cycle_is_rejected(self):
        self.tasks[0]["dependencies"] = [self.tasks[0]["id"]]
        self.assertTrue(
            any("cyclic" in e for e in validate(self.tasks, self.ops, self.spec))
        )

    def test_owner_mismatch_is_rejected(self):
        self.ops[0]["backend_owner"] = "B"
        self.assertTrue(
            any("mismatch" in e for e in validate(self.tasks, self.ops, self.spec))
        )

    def test_undocumented_registered_route_is_rejected(self):
        spec = copy.deepcopy(self.spec)
        spec["paths"]["/api/v1/new-route"] = {"get": {}}
        self.assertTrue(
            any(
                "missing from catalog" in e
                for e in validate(self.tasks, self.ops, spec)
            )
        )


if __name__ == "__main__":
    unittest.main()
