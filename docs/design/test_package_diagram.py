"""Validate the six packages and their directed call relationships."""

import unittest
from pathlib import Path
from xml.etree import ElementTree as ET


class DiagramTest(unittest.TestCase):
    def test_modules_and_calls(self):
        source = Path(__file__).with_name("系统逻辑架构包图.drawio")
        cells = ET.parse(source).findall(".//mxCell")
        by_id = {c.get("id"): c for c in cells}
        self.assertEqual(len(cells), len(by_id))
        for module, code in {
            "passenger": "P",
            "driver": "D",
            "admin": "M",
            "order": "O",
            "auth": "A",
            "intelligent": "I",
        }.items():
            label = by_id[module].get("value")
            self.assertIn(f"({module})", label)
            self.assertIn(f"SS-{code}", label)
        edges = [c for c in cells if c.get("edge") == "1"]
        self.assertCountEqual(
            [(c.get("source"), c.get("target")) for c in edges],
            [
                ("passenger", "auth"),
                ("passenger", "order"),
                ("driver", "order"),
                ("driver", "auth"),
                ("driver", "admin"),
                ("admin", "auth"),
                ("admin", "order"),
                ("order", "intelligent"),
            ],
        )
        self.assertIn("平台审核", by_id["driver-admin-label"].get("value"))
        self.assertIn("司机登录", by_id["driver-auth-label"].get("value"))
        for edge in edges:
            self.assertIn("endArrow=classic", edge.get("style"))
            self.assertTrue(by_id[edge.get("id") + "-label"].get("value"))


if __name__ == "__main__":
    unittest.main()
