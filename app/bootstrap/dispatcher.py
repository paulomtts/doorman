"""The dispatcher's process: `python -m app.bootstrap.dispatcher`. It delivers what the API queued, and stops on SIGTERM
(or SIGINT): it claims nothing more, waits a little for the attempts in flight, and leaves any still running to lose its
lease. It creates no table: the API does, and the dispatcher starts once the API is healthy."""

import logging
import signal
import sys
import threading

import httpx

from app.bootstrap.main import JsonFormatter
from app.bootstrap.settings import DispatcherSettings
from app.bootstrap.wiring import build_relay
from app.platform.callbacks import CallbackTokenClient, Webhooks, webhook_client
from app.platform.clock import SystemClock
from app.platform.loki import Loki
from app.platform.sql import open_engine
from app.worker.dispatcher import Dispatcher

log = logging.getLogger("app.bootstrap.dispatcher")
THREADS = 20
"""Attempts in flight at once."""


def main() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    settings = DispatcherSettings.from_env()
    http = httpx.Client(timeout=10, trust_env=False)
    tokens = CallbackTokenClient(http, settings.keycloak_url, settings.keycloak_realm, settings.callbacks_secret)
    webhooks = Webhooks(webhook_client(), settings.allow_local_callbacks)
    engine = open_engine(settings.database_url, pool_size=THREADS + 5, bounded=True)
    relay = build_relay(engine, SystemClock(), tokens, webhooks, Loki(http, settings.loki_url))
    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda number, frame: stop.set())
    log.info("The dispatcher is running.")
    Dispatcher(relay, threads=THREADS).run(stop)
    log.info("The dispatcher stopped.")


if __name__ == "__main__":
    main()
