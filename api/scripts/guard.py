"""Stop local commands from touching the Neon production branch by accident.

`neon init` wrote the linked branch and its URL to the root .env.local. If a command is about to
use that same database and the branch is `production`, it stops, unless ALLOW_PRODUCTION=1 is
set for that one command (needed in spec 10).
"""

import os
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import make_url

NEON_ENV = Path(__file__).resolve().parents[2] / ".env.local"


def _endpoint(url: str) -> str:
    return (make_url(url).host or "").split(".")[0].removesuffix("-pooler")


def refuse_production(url: str, neon_env: Path = NEON_ENV) -> None:
    linked = dotenv_values(neon_env) if neon_env.exists() else {}
    production_url = linked.get("DATABASE_URL")
    if linked.get("NEON_BRANCH") != "production" or not production_url:
        return
    if _endpoint(url) == _endpoint(production_url) and os.getenv("ALLOW_PRODUCTION") != "1":
        raise SystemExit(
            "Refusing to run: this database is the Neon `production` branch. "
            "Point api/.env at `dev`, or set ALLOW_PRODUCTION=1 if you really mean it."
        )
