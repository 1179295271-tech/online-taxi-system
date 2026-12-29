"""Export schemas for planned C01 contracts without registering placeholder routes."""

import json
from pathlib import Path

from pydantic.json_schema import models_json_schema

from app.modules.driver.contract_bundle import CONTRACTS

ROOT = Path(__file__).resolve().parents[2]


def export():
    _, schema = models_json_schema(
        [(model, "validation") for model in CONTRACTS.values()],
        ref_template="#/components/schemas/{model}",
    )
    bundle = {
        "openapi": "3.1.0",
        "info": {
            "title": "C01 planned contract models",
            "version": "0.1.0",
            "description": "Schema-only consumer contract. Empty paths intentionally: business routes are not yet implemented.",
        },
        "paths": {},
        "components": {"schemas": schema["$defs"]},
        "x-contract-status": "implemented-contracts-pending-team-review",
    }
    dest = ROOT / "docs/api/c01/contracts.openapi.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        json.dumps(bundle, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf8"
    )
    print(dest)


if __name__ == "__main__":
    export()
