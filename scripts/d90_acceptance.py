"""Collect actual JUnit results and D90 measurements; never infer release readiness."""

import argparse
import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def junit(path):
    root = ET.parse(path).getroot()
    result = []
    for case in root.iter("testcase"):
        kind = (
            "failed"
            if any(case.find(k) is not None for k in ("failure", "error"))
            else ("skipped" if case.find("skipped") is not None else "passed")
        )
        module = case.get("classname", "").split(".")[-1]
        result.append(
            {
                "test": module + "." + case.get("name", ""),
                "status": kind,
                "seconds": float(case.get("time", 0)),
            }
        )
    if not result:
        raise ValueError("Empty JUnit evidence")
    return result


def coverage(registry, suites):
    ids = [entry["id"] for entry in registry["cases"]]
    if ids != [f"AC-{i:02d}" for i in range(1, 17)]:
        raise ValueError("Exactly AC-01..AC-16 in order are required")
    results = []
    for entry in registry["cases"]:
        findings = []
        if not entry["evidence"]:
            raise ValueError("Acceptance case lacks test references")
        for reference in entry["evidence"]:
            hits = [
                r
                for r in suites.get(reference["suite"], [])
                if r["test"].split("[", 1)[0] == reference["test"]
            ]
            passed = bool(hits) and all(r["status"] == "passed" for r in hits)
            findings.append({**reference, "count": len(hits), "passed": passed})
        results.append(
            {
                "id": entry["id"],
                "scope": entry["scope"],
                "automated_evidence_passed": all(r["passed"] for r in findings),
                "remaining": entry["remaining"],
                "evidence": findings,
            }
        )
    return results


def collect(backend, mysql, benchmark, experiment, runtime_dir, frontend, out):
    registry_path = ROOT / "docs/development/d90-cases.json"
    registry = json.loads(registry_path.read_text("utf8"))
    suites = {"backend": junit(backend), "mysql": junit(mysql)}
    checks = coverage(registry, suites)
    measured = json.loads(Path(benchmark).read_text("utf8"))
    run = json.loads(Path(experiment).read_text("utf8"))
    web = json.loads(Path(frontend).read_text("utf8"))
    runtime = {}
    files = {
        "backend_junit": backend,
        "mysql_junit": mysql,
        "benchmark": benchmark,
        "experiment": experiment,
        "frontend_vitest": frontend,
        "registry": registry_path,
    }
    for key in ("d90_status_visibility_seconds", "d90_reservation_trigger_seconds"):
        path = Path(runtime_dir) / (key + ".json")
        runtime[key] = json.loads(path.read_text("utf8"))
        files[key] = path
    all_passed = all(
        r["status"] == "passed" for suite in suites.values() for r in suite
    )
    all_passed = all_passed and all(c["automated_evidence_passed"] for c in checks)
    all_passed = (
        all_passed and bool(web.get("success")) and web.get("numFailedTests") == 0
    )
    all_passed = all_passed and measured["route"]["scale_requirement_satisfied"]
    all_passed = (
        all_passed
        and measured["route"]["target_met"]
        and measured["dispatch"]["target_met"]
    )
    all_passed = all_passed and run["status"] == "SUCCEEDED"
    all_passed = (
        all_passed and runtime["d90_status_visibility_seconds"]["stats"]["p95"] <= 5
    )
    all_passed = (
        all_passed and runtime["d90_reservation_trigger_seconds"]["stats"]["p95"] <= 10
    )
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    result = {
        "format": "d90-evidence-v1",
        "code_revision": revision,
        "automated_checks_passed": all_passed,
        "release_ready": False,
        "release_blockers": registry["release_blockers"],
        "acceptance": checks,
        "suites": {
            name: {
                "passed": sum(r["status"] == "passed" for r in rows),
                "failed": sum(r["status"] == "failed" for r in rows),
                "skipped": sum(r["status"] == "skipped" for r in rows),
                "tests": rows,
            }
            for name, rows in suites.items()
        },
        "frontend": {
            k: web.get(k)
            for k in ("success", "numPassedTests", "numFailedTests", "numPendingTests")
        },
        "runtime": runtime,
        "performance": measured,
        "experiment": {
            k: run[k]
            for k in ("run_id", "status", "config", "versions", "metrics", "artifacts")
        },
        "source_sha256": {name: file_hash(path) for name, path in files.items()},
    }
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf8"
    )
    return all_passed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for field in (
        "backend",
        "mysql",
        "benchmark",
        "experiment",
        "runtime-dir",
        "frontend",
        "out",
    ):
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args(argv)
    if not collect(**vars(args)):
        raise SystemExit(
            "Acceptance evidence missing or failed; report retained, release_ready=false"
        )
    print("D90 automated evidence verified; release blockers remain explicit.")


if __name__ == "__main__":
    main()
