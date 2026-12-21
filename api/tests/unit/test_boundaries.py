"""Hard rule 1 in CLAUDE.md: app/domain never depends on agents, tools, graphs or an LLM."""

import ast
from pathlib import Path

DOMAIN = Path(__file__).resolve().parents[2] / "app" / "domain"
ALLOWED_APP = ("app.domain", "app.schemas", "app.models.enums")
FORBIDDEN = ("langchain", "langgraph", "langsmith", "sqlalchemy")


def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"relative import in {path.name}"
            names.add(node.module or "")
    return names


def test_domain_imports_only_pure_modules():
    files = list(DOMAIN.glob("*.py"))
    assert len(files) >= 10
    for path in files:
        for name in _imports(path):
            assert not name.startswith(FORBIDDEN), f"{path.name} imports {name}"
            if name.startswith("app"):
                assert name.startswith(ALLOWED_APP), f"{path.name} imports {name}"
