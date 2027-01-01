"""Export PrivaPrompt FastAPI OpenAPI schema as JSON."""

from __future__ import annotations

import json
from pathlib import Path

from api.main import create_app


def main() -> None:
    app = create_app(warmup=False)
    output = Path(__file__).resolve().parent.parent / "openapi.json"
    output.write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
    print(f"Exported OpenAPI schema to {output}")


if __name__ == "__main__":
    main()
