"""Every route doorman serves can be called through the Python SDK.

The SDK lists the routes it calls in `clients/python/src/doorman_client/routes.py`, and its own tests check that each
listed route is called by the method named. This test reads that table without importing the SDK and compares it with
the routes of every router under `app/web/routes/`, the only place routes are declared: a new route fails here until
the SDK covers it.
"""

import ast
import pkgutil
from pathlib import Path

from fastapi.routing import APIRoute

import app.web.routes
from app.web.routes import credits, health, logs, members, operator, registration, relay, resources

ROUTERS = {
    "credits": credits,
    "health": health,
    "logs": logs,
    "members": members,
    "operator": operator,
    "registration": registration,
    "relay": relay,
    "resources": resources,
}

SDK_ROUTES = Path(__file__).parents[3] / "clients/python/src/doorman_client/routes.py"


def served() -> set[tuple[str, str]]:
    routes = [route for module in ROUTERS.values() for route in module.router.routes if isinstance(route, APIRoute)]
    return {(method, route.path) for route in routes for method in route.methods}


def listed_by_the_sdk() -> set[tuple[str, str]]:
    tree = ast.parse(SDK_ROUTES.read_text())
    table = next(node.value for node in tree.body if isinstance(node, ast.AnnAssign) and node.target.id == "ROUTES")
    return set(ast.literal_eval(table))


def test_every_route_module_is_read_here():
    assert {module.name for module in pkgutil.iter_modules(app.web.routes.__path__)} == set(ROUTERS)


def test_the_sdk_lists_exactly_the_routes_doorman_serves():
    assert served() == listed_by_the_sdk()
