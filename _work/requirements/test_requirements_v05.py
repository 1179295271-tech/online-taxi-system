"""检查 V0.5 的章节、需求追踪、原图和费用样例。仅依赖 Python 标准库。"""
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from decimal import Decimal
import re
import unittest

OUT = Path(__file__).resolve().parents[2] / "outputs"
BASE = "网约车预约管理系统_需求规格说明书_V0."
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def read(version):
    with ZipFile(OUT / (BASE + version + ".docx")) as archive:
        return ET.fromstring(archive.read("word/document.xml"))


def text(node):
    return "".join(x.text or "" for x in node.iter(W + "t"))


def ids(doc):
    return [text(row.find(W + "tc")) for row in doc.iter(W + "tr")]


class RequirementsV05(unittest.TestCase):
    def setUp(self):
        self.doc = read("5")
        self.body = text(self.doc)

    def test_traceability(self):
        labels = ids(self.doc)
        for prefix, count in (("FR", 34), ("BR", 15), ("AC", 16), ("UI", 10), ("IF", 5)):
            self.assertEqual([x for x in labels if x.startswith(prefix + "-")],
                             [f"{prefix}-{i:02}" for i in range(1, count + 1)])
        use_cases = [x for x in labels if x.startswith("UC-")]
        self.assertEqual(len(use_cases), 49)
        self.assertEqual(use_cases, [x for x in ids(read("4")) if x.startswith("UC-")])
        self.assertEqual(set(re.findall(r"NFR-\d\d", self.body)),
                         {f"NFR-{i:02}" for i in range(1, 27)})

    def test_original_figures(self):
        self.assertEqual(len(list(self.doc.iter(W + "tbl"))), 47)
        self.assertEqual(len(list(self.doc.iter(W + "drawing"))), 16)
        with ZipFile(OUT / (BASE + "4.docx")) as src, ZipFile(OUT / (BASE + "5.docx")) as dst:
            for name in src.namelist():
                if name.startswith("word/media/"):
                    self.assertEqual(src.read(name), dst.read(name))

    def test_scope(self):
        for phrase in ("V0.5", "高德地图", "真实短信", "加权匈牙利算法", "Dijkstra",
                       "随机森林回归", "历史平均速度", "不计费", "预留名额", "接单成功率"):
            self.assertIn(phrase, self.body)
        for obsolete in ("Leaflet", "匹配成功率", "V0.4"):
            self.assertNotIn(obsolete, self.body)

    def test_fare_example(self):
        for km, minutes, expected in ((12, 28, "24.60"), (13, 32, "27.60")):
            total = 8 + max(km - 3, 0) * Decimal("1.80") + max(minutes - 10, 0) * Decimal("0.30") - 5
            self.assertEqual(total, Decimal(expected))
            self.assertIn("＝" + expected + "元", self.body)


if __name__ == "__main__":
    unittest.main()

