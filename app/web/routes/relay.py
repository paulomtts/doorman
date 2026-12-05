import json
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, NoReturn

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.modules.apps.application.controller import AppsController
from app.modules.apps.contract import Admitted
from app.modules.relay.application.controller import RelayController
from app.modules.relay.contract import (
    MOST_EVENTS,
    MOST_IDS,
    MOST_TARGETS,
    CancelDeliveries,
    Cancelled,
    DeliveriesListed,
    DeliveriesRead,
    DeliveryView,
    Full,
    ListDeliveries,
    ListSubscriptions,
    Published,
    PublishEvent,
    ReadDeliveries,
    Refused,
    Rejected,
    SendJobs,
    Sent,
    Short,
    Subscribe,
    Subscribed,
    SubscriptionsListed,
    TooLarge,
    Unknown,
    Unreachable,
    Unsubscribe,
    Unsubscribed,
)
from app.web.dependencies import PER_ADDRESS, PER_APP, apps_controller, calling_app, per_entry, relay_controller, sending_app

router = APIRouter()

NO_SUCH_APP = "No such app, or it does not accept this from you."
NO_SUCH_DELIVERY = "No such delivery."
NO_SUCH_EVENT = "No such event, or its publisher does not let this app hear it."
REFUSED = "The app is disabled, or its token was issued before its last cut-off."


SENT_FIELDS = ("to", "name", "payload", "max_wait", "spend", "key")
PUBLISHED_FIELDS = ("payload", "max_wait", "spend", "key")


def known_fields(fields: tuple[str, ...]) -> Callable[[Request], Awaitable[None]]:
    """A dependency that refuses a field the route does not take rather than ignoring it: the sender or publisher
    above all, which is always the app the token names. Declared after the caller's admission, so it runs only once
    the caller is admitted and counted."""

    async def check(request: Request) -> None:
        try:
            body = await request.json()
        except ValueError, RecursionError:
            return
        unknown = sorted(set(body) - set(fields)) if isinstance(body, dict) else []
        if unknown:
            raise HTTPException(422, f"Unknown fields: {', '.join(_sendable(name) for name in unknown)}.")

    return check


class IdsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(max_length=MOST_IDS)


class EventsBody(BaseModel):
    """Events written `<publisher>.<event>`; a raw list of more than 100 is refused before repeats are removed."""

    model_config = ConfigDict(extra="forbid")
    events: list[str] = Field(max_length=MOST_EVENTS)


class SubscriptionBody(EventsBody):
    endpoint: str


@router.post("/jobs")
def send(
    request: Request,
    to: Annotated[str | Annotated[list[str], Field(max_length=MOST_TARGETS)], Body()],
    name: Annotated[str, Body()],
    payload: Annotated[Any, Body()] = None,
    max_wait: Annotated[StrictInt | None, Body()] = None,
    spend: Annotated[dict[str, StrictInt] | None, Body()] = None,
    key: Annotated[str | None, Body()] = None,
    caller: Admitted = Depends(sending_app),
    known: None = Depends(known_fields(SENT_FIELDS)),
    relay: RelayController = Depends(relay_controller),
    apps: AppsController = Depends(apps_controller),
) -> dict:
    """One job for each app named, each of which must accept the job's name from the sender. The payload goes on as
    the JSON text of the value sent, its letters as they are: a payload is measured as that text's UTF-8 bytes."""
    targets = (to,) if isinstance(to, str) else tuple(dict.fromkeys(to))
    per_entry(request, apps, caller.app, "send-", len(targets), PER_APP, PER_ADDRESS)
    command = SendJobs(caller.app, targets, name, _encoded(payload), max_wait, spend or {}, key, caller.issued_at)
    match relay.send(command):
        case Sent(ids, charged):
            return {"ids": dict(ids), "charged": dict(charged)}
        case Unknown():
            raise HTTPException(404, NO_SUCH_APP)
        case Full():
            raise HTTPException(429, "The receiver has 10,000 deliveries waiting, or 1,000 from this sender.")
        case failure:
            _refuse_send(failure)


@router.post("/events/{event}")
def publish(
    event: str,
    payload: Annotated[Any, Body()] = None,
    max_wait: Annotated[StrictInt | None, Body()] = None,
    spend: Annotated[dict[str, StrictInt] | None, Body()] = None,
    key: Annotated[str | None, Body()] = None,
    caller: Admitted = Depends(sending_app),
    known: None = Depends(known_fields(PUBLISHED_FIELDS)),
    relay: RelayController = Depends(relay_controller),
) -> dict:
    """One copy of the event for each app subscribed to it that the app's definition lets hear it. The publisher is
    told how many copies were made and how many subscribers were skipped for a full queue, never which."""
    command = PublishEvent(caller.app, event, _encoded(payload), max_wait, spend or {}, key, caller.issued_at)
    match relay.publish(command):
        case Published(id, copies, skipped, charged):
            return {"id": id, "copies": copies, "skipped": skipped, "charged": dict(charged)}
        case failure:
            _refuse_send(failure)


@router.put("/subscriptions", status_code=204)
def subscribe(
    body: SubscriptionBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    relay: RelayController = Depends(relay_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Subscribes the app to each event named, at one of its endpoints: each or none. An event that does not exist and
    one whose publisher does not let the app hear it read the same."""
    events = _counted(request, apps, caller, body.events)
    match relay.subscribe(Subscribe(caller.app, events, body.endpoint, caller.issued_at)):
        case Subscribed():
            return Response(status_code=204)
        case Unknown():
            raise HTTPException(404, NO_SUCH_EVENT)
        case failure:
            _refuse_send(failure)


@router.post("/subscriptions/remove", status_code=204)
def unsubscribe(
    body: EventsBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    relay: RelayController = Depends(relay_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Ends the app's subscription to each event named; one it does not hold is already ended."""
    match relay.unsubscribe(Unsubscribe(caller.app, _counted(request, apps, caller, body.events), caller.issued_at)):
        case Unsubscribed():
            return Response(status_code=204)
        case failure:
            _refuse_send(failure)


@router.get("/subscriptions")
def subscriptions(caller: Admitted = Depends(calling_app), relay: RelayController = Depends(relay_controller)) -> dict:
    """The app's own subscriptions."""
    match relay.subscriptions(ListSubscriptions(caller.app)):
        case SubscriptionsListed(listed):
            return {"subscriptions": [{"event": each.event, "endpoint": each.endpoint} for each in listed]}
        case failure:
            _refuse(failure)


@router.get("/deliveries/{id}")
def read_one(id: str, caller: Admitted = Depends(calling_app), relay: RelayController = Depends(relay_controller)) -> dict:
    """A delivery the app sent, as of now."""
    match relay.read(ReadDeliveries(caller.app, (id,))):
        case DeliveriesRead(deliveries):
            return _shown(deliveries[0])
        case failure:
            _refuse(failure)


@router.post("/deliveries/read")
def read(
    body: IdsBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    relay: RelayController = Depends(relay_controller),
    apps: AppsController = Depends(apps_controller),
) -> dict:
    """Each delivery named, once, in the order named; 404 when one is not among those the app sent."""
    match relay.read(ReadDeliveries(caller.app, _counted(request, apps, caller, body.ids))):
        case DeliveriesRead(deliveries):
            return {"deliveries": [_shown(delivery) for delivery in deliveries]}
        case failure:
            _refuse(failure)


@router.get("/deliveries")
def list_deliveries(
    status: str | None = None,
    publication: str | None = None,
    after: str | None = None,
    caller: Admitted = Depends(calling_app),
    relay: RelayController = Depends(relay_controller),
) -> dict:
    """What the app sent, in ID order, 100 a page: `next` is the ID to list after, null on the last page."""
    match relay.list(ListDeliveries(caller.app, status, publication, after)):
        case DeliveriesListed(deliveries, following):
            return {"deliveries": [_shown(delivery) for delivery in deliveries], "next": following}
        case failure:
            _refuse(failure)


@router.post("/deliveries/cancel")
def cancel(
    body: IdsBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    relay: RelayController = Depends(relay_controller),
    apps: AppsController = Depends(apps_controller),
) -> dict:
    """Cancels each delivery named that the app sent and that still waits; `cancelled` names those that were. One in
    flight, final, or not the app's is not cancelled."""
    match relay.cancel(CancelDeliveries(caller.app, _counted(request, apps, caller, body.ids))):
        case Cancelled(ids):
            return {"cancelled": list(ids)}
        case failure:
            _refuse(failure)


def _counted(request: Request, apps: AppsController, caller: Admitted, entries: list[str]) -> tuple[str, ...]:
    """The entries (IDs or events) once each, counted once each against the app's and the address's limits before
    anything is done."""
    unique = tuple(dict.fromkeys(entries))
    per_entry(request, apps, caller.app, "", len(unique), PER_APP, PER_ADDRESS)
    return unique


def _encoded(payload: Any) -> str:
    """The payload as the JSON text of the value sent, its letters as they are: measured as that text's UTF-8 bytes."""
    try:
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    except RecursionError:
        raise HTTPException(422, "The payload is nested too deeply.") from None


def _sendable(name: str) -> str:
    """A field's name as an answer can carry it: a lone surrogate, which no UTF-8 text can hold, as its escape."""
    return name.encode("utf-8", "backslashreplace").decode("utf-8")


def _shown(delivery: DeliveryView) -> dict:
    return {
        "id": delivery.id,
        "kind": delivery.kind,
        "to": delivery.to,
        "name": delivery.name,
        "status": delivery.status,
        "attempts": delivery.attempts,
        "http_status": delivery.http_status,
        "publication": delivery.publication,
    }


def _refuse_send(result: Short | TooLarge | Refused | Rejected | Unreachable) -> NoReturn:
    match result:
        case Short(retry_after):
            headers = None if retry_after is None else {"Retry-After": str(retry_after)}
            raise HTTPException(402, "A balance to spend from is short.", headers)
        case TooLarge():
            raise HTTPException(413, "A payload is at most 64 KiB (65,536 bytes) once encoded.")
        case Refused():
            raise HTTPException(401, REFUSED)
        case failure:
            _refuse(failure)


def _refuse(result: Unknown | Rejected | Unreachable) -> NoReturn:
    match result:
        case Unknown():
            raise HTTPException(404, NO_SUCH_DELIVERY)
        case Rejected(reason):
            raise HTTPException(422, reason)
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")
