"""用 Node 24 读取乘客页实际样例，交给 A01 / D01 的模型校验。使用后端虚拟环境运行。"""

import json
import subprocess
from pathlib import Path

from app.core.http import ErrorResponse, Page
from app.modules.order import schemas


def main() -> None:
    frontend = Path(__file__).resolve().parents[1] / "frontend"
    script = 'import * as f from "./src/views/passenger/fixtures.ts"; console.log(JSON.stringify(f));'
    fixtures = json.loads(
        subprocess.check_output(
            ["node", "--input-type=module", "-e", script],
            cwd=frontend,
        )
    )
    models = {
        "quoteRequest": schemas.QuoteRequest,
        "quote": schemas.QuoteDTO,
        "immediate": schemas.CreateOrderRequest,
        "reservation": schemas.CreateOrderRequest,
        "sampleOrder": schemas.OrderDTO,
        "conflict": schemas.StateConflictResponse,
        "expired": schemas.QuoteChangedResponse,
        "unavailable": ErrorResponse,
        "emptyHistory": Page[schemas.OrderSummary],
    }
    for name, model in models.items():
        model.model_validate(fixtures[name])
        print(f"{name}: {model.__name__} OK")


if __name__ == "__main__":
    main()
