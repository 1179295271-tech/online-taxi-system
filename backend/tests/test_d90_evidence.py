"""Guard against marking missing/skipped evidence as acceptance success."""

import ast
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("d90", ROOT / "scripts/d90_acceptance.py")
d90 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d90)


def test_matrix_covers_all_acceptance_items_and_references_real_tests():
    registry = json.loads((ROOT / "docs/development/d90-cases.json").read_text("utf8"))
    results = d90.coverage(registry, {})
    assert len(results) == 16 and not any(r["automated_evidence_passed"] for r in results)
    for item in registry["cases"]:
        for reference in item["evidence"]:
            module, name = reference["test"].split(".")
            directory = "tests" if reference["suite"] == "backend" else "mysql_tests"
            tree = ast.parse((ROOT / "backend" / directory / (module + ".py")).read_text("utf8"))
            assert any(isinstance(node, ast.FunctionDef) and node.name == name for node in tree.body), (
                reference
            )


@pytest.mark.parametrize(
    "tag,status",
    [("", "passed"), ("<failure/>", "failed"), ("<error/>", "failed"), ("<skipped/>", "skipped")],
)
def test_junit_outcome_is_not_inferred_from_test_presence(tmp_path, tag, status):
    path = tmp_path / "evidence.xml"
    path.write_text(
        '<testsuite><testcase classname="tests.test_case" name="test_a[x]">'
        + tag
        + "</testcase></testsuite>",
        "utf8",
    )
    assert d90.junit(path)[0]["status"] == status


def test_empty_evidence_rejected(tmp_path):
    path = tmp_path / "empty.xml"
    path.write_text("<testsuite/>", "utf8")
    with pytest.raises(ValueError, match="Empty"):
        d90.junit(path)


def test_parameterized_case_requires_every_observed_parameter_to_pass():
    registry = json.loads((ROOT / "docs/development/d90-cases.json").read_text("utf8"))
    suites = {"backend": [], "mysql": []}
    for item in registry["cases"]:
        for reference in item["evidence"]:
            suites[reference["suite"]].append({"test": reference["test"] + "[a]", "status": "passed"})
    assert all(r["automated_evidence_passed"] for r in d90.coverage(registry, suites))
    ref = registry["cases"][0]["evidence"][0]
    suites[ref["suite"]].append({"test": ref["test"] + "[b]", "status": "skipped"})
    assert not d90.coverage(registry, suites)[0]["automated_evidence_passed"]
