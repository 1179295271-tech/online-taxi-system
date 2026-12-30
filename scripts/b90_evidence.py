"""用独立执行产生的 JUnit 结果复核 D90 验收索引，仅保留测试名和计数。"""

import argparse
import json
from pathlib import Path

from d90_acceptance import ROOT, coverage, junit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", type=Path, nargs="+", required=True)
    parser.add_argument("--mysql", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    suites = {
        "backend": [case for path in args.backend for case in junit(path)],
        "mysql": junit(args.mysql),
    }
    for name, cases in suites.items():
        if any(c["status"] != "passed" for c in cases):
            parser.error(f"{name} 有失败、异常或跳过的用例")
        if len({c["test"] for c in cases}) != len(cases):
            parser.error(f"{name} 有重复的测试记录，请使用不重叠的结果文件")
    index = ROOT / "docs/development/d90-cases.json"
    verified = {}
    for case in coverage(json.loads(index.read_text("utf8")), suites):
        if not case["automated_evidence_passed"]:
            parser.error(f"{case['id']} 缺少通过的自动化证据")
        verified[case["id"]] = {
            f"{r['suite']}/{r['test']}": r["count"] for r in case["evidence"]
        }
    report = {
        "index": index.name,
        "passed": {name: len(cases) for name, cases in suites.items()},
        "selected_passing_counts": verified,
    }
    with args.out.open("x", encoding="utf8") as dest:
        print(json.dumps(report, indent=2), file=dest)
    print(f"{len(verified)} 项已核对，浏览器与人工复核另见 B90 验收记录。")


if __name__ == "__main__":
    main()
