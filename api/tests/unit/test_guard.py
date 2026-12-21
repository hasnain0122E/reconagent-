import pytest

from scripts.guard import refuse_production

PRODUCTION = "postgresql://u:p@ep-prod-1-pooler.x.neon.tech/db"
SAME_ENDPOINT = "postgresql+psycopg://u:p@ep-prod-1.x.neon.tech/db"
DEV = "postgresql+psycopg://u:p@ep-dev-2.x.neon.tech/db"


@pytest.fixture
def neon_env(tmp_path):
    path = tmp_path / ".env.local"
    path.write_text(f"DATABASE_URL={PRODUCTION}\nNEON_BRANCH=production\n")
    return path


def test_production_is_refused_even_through_the_other_host(neon_env, monkeypatch):
    monkeypatch.delenv("ALLOW_PRODUCTION", raising=False)
    with pytest.raises(SystemExit, match="production"):
        refuse_production(SAME_ENDPOINT, neon_env)


def test_production_is_allowed_on_purpose(neon_env, monkeypatch):
    monkeypatch.setenv("ALLOW_PRODUCTION", "1")
    refuse_production(SAME_ENDPOINT, neon_env)


def test_other_databases_are_allowed(neon_env, tmp_path):
    refuse_production(DEV, neon_env)
    refuse_production(SAME_ENDPOINT, tmp_path / "missing")
