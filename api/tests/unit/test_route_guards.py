"""Spec 09 hardening & G-18: every route except /health and /auth/login must have a role check."""

from collections.abc import Iterator
from typing import Any

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from app.main import app

PUBLIC_ROUTES = {
    ("GET", "/health"),
    ("POST", "/auth/login"),
}


def _iter_api_routes(routes: list[Any]) -> Iterator[APIRoute]:
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from _iter_api_routes(route.original_router.routes)


def _dependency_names(dependant: Dependant) -> list[str]:
    names: list[str] = []
    if dependant.call is not None:
        names.append(getattr(dependant.call, "__qualname__", str(dependant.call)))
    for sub in dependant.dependencies:
        names.extend(_dependency_names(sub))
    return names


def test_g18_every_non_public_route_has_role_dependency() -> None:
    routes = list(_iter_api_routes(app.routes))
    assert len(routes) >= 35, "Expected all API routers to be discovered"

    missing: list[str] = []
    seen_public: set[tuple[str, str]] = set()
    for route in routes:
        methods = sorted(m for m in route.methods if m not in {"HEAD", "OPTIONS"})
        names = _dependency_names(route.dependant)
        has_role_guard = any("require_roles" in name for name in names)
        for method in methods:
            key = (method, route.path)
            if key in PUBLIC_ROUTES:
                seen_public.add(key)
                continue
            if not has_role_guard:
                missing.append(f"{method} {route.path} (deps={names})")

    assert seen_public == PUBLIC_ROUTES
    assert missing == [], f"Routes missing require_roles dependency: {missing}"
