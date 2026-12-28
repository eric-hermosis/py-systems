import json
from pathlib import Path

from fastapi import FastAPI

from application.controllers import router


def export() -> None:
    schema = FastAPI(title="Administration")
    schema.include_router(router)
    target = Path(__file__).resolve().parents[1] / "web/openapi.json"
    target.write_text(json.dumps(schema.openapi(), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    export()
