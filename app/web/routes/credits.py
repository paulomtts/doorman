from collections.abc import Sequence
from dataclasses import fields, replace
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.kernel.refill import STEADY, Refill
from app.modules.apps.application.controller import AppsController
from app.modules.apps.contract import Admitted
from app.modules.credits.application.controller import CreditsController
from app.modules.credits.contract import (
    MOST_ENTRIES,
    Balance,
    BalancesListed,
    BalancesRead,
    ChargeCredits,
    Charged,
    CreateBalances,
    Created,
    DeleteBalances,
    Deleted,
    Full,
    GiveCredits,
    Given,
    ListBalances,
    Missing,
    NewBalances,
    ReadBalances,
    Rejected,
    Short,
    TakeCredits,
    Taken,
    Unreachable,
)
from app.web.dependencies import CREDITS_PER_ADDRESS, CREDITS_PER_APP, apps_controller, crediting_app, credits_controller, per_entry


async def valid_text(request: Request) -> None:
    """A JSON body may spell a lone surrogate (`"\\ud800"`), which is no Unicode text: no name, key or other text
    holding one goes further, as neither the database nor an answer could carry it."""
    try:
        body = await request.json()
    except ValueError:
        return
    if not _encodable(body):
        raise HTTPException(422, "Text in the body must be valid Unicode, with no lone surrogates.")


def _encodable(value: object) -> bool:
    if isinstance(value, str):
        return not any(0xD800 <= ord(character) <= 0xDFFF for character in value)
    if isinstance(value, dict):
        return all(_encodable(key) and _encodable(item) for key, item in value.items())
    if isinstance(value, list):
        return all(_encodable(item) for item in value)
    return True


router = APIRouter(dependencies=[Depends(valid_text)])


WHOLE = ("capacity", "start")
WHOLE_IN_REFILL = ("amount", "per")


async def well_formed(request: Request) -> None:
    """What the body's types alone would let through: an unknown field, here or in the refill, is refused rather than
    ignored; a count is a JSON whole number, never `true`, "5" or 1.5 made into one; and at most `MOST_ENTRIES`
    names, refused before they are counted."""
    try:
        body = await request.json()
    except ValueError:
        return
    if not isinstance(body, dict):
        return
    refill = body.get("refill")
    refill = refill if isinstance(refill, dict) else {}
    unknown = sorted(set(body) - {field.name for field in fields(NewBalances)})
    unknown += sorted(f"refill.{name}" for name in set(refill) - {field.name for field in fields(Refill)})
    if unknown:
        raise HTTPException(422, f"Unknown fields: {', '.join(unknown)}.")
    counts = [body.get(name) for name in WHOLE] + [refill.get(name) for name in WHOLE_IN_REFILL]
    if not all(count is None or type(count) is int for count in counts):
        raise HTTPException(422, "The capacity, start, and the refill's amount and period are whole numbers.")
    if isinstance(body.get("names"), list) and len(body["names"]) > MOST_ENTRIES:
        raise HTTPException(422, f"Name 1 to {MOST_ENTRIES} balances at a time.")


class MoveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amounts: dict[str, StrictInt] = Field(max_length=MOST_ENTRIES)
    key: Annotated[str, Field(min_length=1)] | None = None


class NamesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    names: list[str] = Field(max_length=MOST_ENTRIES)


@router.put("/credits", status_code=204)
def create(
    body: NewBalances,
    request: Request,
    caller: Admitted = Depends(crediting_app),
    known: None = Depends(well_formed),
    credits: CreditsController = Depends(credits_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Makes each balance named, full unless `start` says less; one that exists takes the settings and keeps its
    amount. With no refill, a balance never refills."""
    balances = replace(body, names=_counted(request, apps, caller, body.names), refill=_canonical(body.refill))
    match credits.create(CreateBalances(caller.app, balances)):
        case Created():
            return Response(status_code=204)
        case failure:
            _refuse(failure)


@router.post("/credits/take")
def take(
    body: MoveBody,
    request: Request,
    caller: Admitted = Depends(crediting_app),
    credits: CreditsController = Depends(credits_controller),
    apps: AppsController = Depends(apps_controller),
) -> dict:
    """Every amount from its balance, or none. Not enough is an answer, not an error: `ok` is false, `left` is what
    each holds, and `retry_after` the seconds until it would be enough, null when it never will by itself."""
    _counted(request, apps, caller, list(body.amounts))
    match credits.take(TakeCredits(caller.app, body.amounts, body.key)):
        case Taken(left):
            return {"ok": True, "left": dict(left), "retry_after": None}
        case Short(left, retry_after):
            return {"ok": False, "left": dict(left), "retry_after": retry_after}
        case failure:
            _refuse(failure)


@router.post("/credits/give")
def give(
    body: MoveBody,
    request: Request,
    caller: Admitted = Depends(crediting_app),
    credits: CreditsController = Depends(credits_controller),
    apps: AppsController = Depends(apps_controller),
) -> dict:
    """Every amount back to its balance, none above its capacity."""
    _counted(request, apps, caller, list(body.amounts))
    match credits.give(GiveCredits(caller.app, body.amounts, body.key)):
        case Given(left):
            return {"left": dict(left)}
        case failure:
            _refuse(failure)


@router.post("/credits/charge")
def charge(
    body: MoveBody,
    request: Request,
    caller: Admitted = Depends(crediting_app),
    credits: CreditsController = Depends(credits_controller),
    apps: AppsController = Depends(apps_controller),
) -> dict:
    """Every amount from its balance, whatever it holds: a balance may go below zero."""
    _counted(request, apps, caller, list(body.amounts))
    match credits.charge(ChargeCredits(caller.app, body.amounts, body.key)):
        case Charged(left):
            return {"left": dict(left)}
        case failure:
            _refuse(failure)


@router.post("/credits/read")
def read(
    body: NamesBody,
    request: Request,
    caller: Admitted = Depends(crediting_app),
    credits: CreditsController = Depends(credits_controller),
    apps: AppsController = Depends(apps_controller),
) -> dict:
    """Each balance named as of now, in the order named."""
    names = _counted(request, apps, caller, body.names)
    match credits.read(ReadBalances(caller.app, names)):
        case BalancesRead(balances):
            return {"balances": [_shown(balance) for balance in balances]}
        case failure:
            _refuse(failure)


@router.get("/credits")
def list_balances(
    prefix: str = "",
    after: str | None = None,
    caller: Admitted = Depends(crediting_app),
    credits: CreditsController = Depends(credits_controller),
) -> dict:
    """The app's balances as of now, in name order, a page at a time: `next` is the name to list after, null on the last
    page. Counted once, as a page costs a bounded amount of work."""
    match credits.list(ListBalances(caller.app, prefix, after)):
        case BalancesListed(balances, following):
            return {"balances": [_shown(balance) for balance in balances], "next": following}
        case failure:
            _refuse(failure)


@router.post("/credits/delete", status_code=204)
def delete(
    body: NamesBody,
    request: Request,
    caller: Admitted = Depends(crediting_app),
    credits: CreditsController = Depends(credits_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Removes each balance named; one that does not exist is passed over."""
    names = _counted(request, apps, caller, body.names)
    match credits.delete(DeleteBalances(caller.app, names)):
        case Deleted():
            return Response(status_code=204)
        case failure:
            _refuse(failure)


def _counted(request: Request, apps: AppsController, caller: Admitted, names: Sequence[str]) -> tuple[str, ...]:
    """The names once each, counted once each against the credit limits before anything is done."""
    unique = tuple(dict.fromkeys(names))
    per_entry(request, apps, caller.app, "credits-", len(unique), CREDITS_PER_APP, CREDITS_PER_ADDRESS)
    return unique


def _canonical(refill: Refill) -> Refill:
    return refill if refill.mode == STEADY else Refill(refill.mode)


def _shown(balance: Balance) -> dict:
    refill = {"mode": balance.refill.mode, "amount": balance.refill.amount, "per": balance.refill.per}
    return {"name": balance.name, "amount": balance.amount, "capacity": balance.capacity, "refill": refill}


def _refuse(result: Missing | Rejected | Full | Unreachable) -> NoReturn:
    match result:
        case Missing(names):
            raise HTTPException(404, f"No balance is named: {', '.join(names)}.")
        case Rejected(reason) | Full(reason):
            raise HTTPException(422, reason)
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")
