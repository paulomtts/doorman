import httpx
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from app.bootstrap.migrations import m0001_initial
from app.bootstrap.settings import Settings
from app.bootstrap.wiring import build
from app.platform.clock import SystemClock
from app.platform.sql import open_engine
from app.platform.sql.locks import DbLocks
from app.web.body_limit import BodyLimit
from app.web.responses import invalid_request
from app.web.routes import credits, health, logs, members, operator, registration, relay, resources


def build_app(settings: Settings) -> FastAPI:
    engine = open_engine(settings.database_url)
    m0001_initial.upgrade(engine)
    web = FastAPI(title="doorman")
    web.add_exception_handler(RequestValidationError, invalid_request)
    web.add_middleware(BodyLimit)
    web.state.apps, web.state.access, web.state.logs, web.state.credits, web.state.relay = build(
        settings, engine, SystemClock(), httpx.Client(timeout=10), DbLocks(settings.database_url)
    )
    for routes in (health, operator, registration, members, resources, logs, credits, relay):
        web.include_router(routes.router)
    return web
