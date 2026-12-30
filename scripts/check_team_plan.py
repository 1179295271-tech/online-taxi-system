"""Check dependency cycles, ownership, FR coverage and implemented route registration."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTTP = {"get", "post", "put", "patch", "delete", "head", "options"}
OWNERS = set("ABCD")


def validate(tasks, operations, spec):
    errors = []
    ids = [t["id"] for t in tasks]
    by_id = {t["id"]: t for t in tasks}
    if len(ids) != len(set(ids)):
        errors.append("duplicate task IDs")
    for t in tasks:
        if t["owner"] not in OWNERS:
            errors.append(f"invalid task owner {t['id']}")
        for dep in t["dependencies"]:
            if dep not in by_id:
                errors.append(f"missing dependency {t['id']} -> {dep}")
            elif by_id[dep]["stage"] > t["stage"]:
                errors.append(f"dependency scheduled later {t['id']} -> {dep}")
        if t["status"] == "done" and not t.get("pr"):
            errors.append(f"completed task has no PR {t['id']}")
    active, visited = set(), set()

    def visit(key):
        if key in active:
            errors.append(f"cyclic dependency through {key}")
            return
        if key in visited or key not in by_id:
            return
        active.add(key)
        for dep in by_id[key]["dependencies"]:
            visit(dep)
        active.remove(key)
        visited.add(key)

    for key in by_id:
        visit(key)
    declared, api_ids, planned_keys = set(), set(), set()
    registered = {
        (m.upper(), p)
        for p, methods in spec.get("paths", {}).items()
        for m in methods
        if m in HTTP
    }
    registered.update(("WS", path) for path in spec.get("x-websocket-paths", []))
    frs = {f for t in tasks if t["stage"] != 7 for f in t["requirements"]}
    for n in range(1, 35):
        if f"FR-{n:02}" not in frs:
            errors.append(f"missing FR-{n:02}")
    for o in operations:
        key = (o["method"], o["path"])
        if key in declared or o["id"] in api_ids:
            errors.append(f"duplicate API {key}")
        declared.add(key)
        api_ids.add(o["id"])
        if o["task"] not in by_id:
            errors.append(f"unknown API task {o['id']}")
        elif o["backend_owner"] != by_id[o["task"]]["owner"]:
            errors.append(f"API/task owner mismatch {o['id']}")
        if o["backend_owner"] not in OWNERS:
            errors.append(f"invalid API owner {o['id']}")
        full = (
            o["path"] if o["path"].startswith("/internal/") else "/api/v1" + o["path"]
        )
        planned_keys.add((o["method"], full))
        if (
            o["status"] in {"implemented", "partial"}
            and (o["method"], full) not in registered
        ):
            errors.append(f"implemented operation absent from OpenAPI {key}")
        if o["status"] not in {"implemented", "partial", "planned"}:
            errors.append(f"invalid API status {o['id']}")
        if o["source"] not in {"design", "existing", "proposed"}:
            errors.append(f"invalid API source {o['id']}")
    for key in registered - planned_keys:
        errors.append(f"registered operation missing from catalog {key}")
    names = {f"{m} {p}" for m, p in declared}
    for t in tasks:
        for key in t["uses"]:
            if key not in names:
                errors.append(f"unknown operation in {t['id']}: {key}")
    return errors


def main():
    tasks = json.loads((ROOT / "docs/development/tasks.json").read_text("utf8"))[
        "tasks"
    ]
    ops = json.loads((ROOT / "docs/api/catalog.json").read_text("utf8"))["operations"]
    spec = json.loads((ROOT / "docs/api/openapi.json").read_text("utf8"))
    errors = validate(tasks, ops, spec)
    if errors:
        raise SystemExit("\n".join(errors))
    print(
        f"Team plan passed: {len(tasks)} tasks, {len(ops)} operations, FR-01 through FR-34."
    )


if __name__ == "__main__":
    main()
