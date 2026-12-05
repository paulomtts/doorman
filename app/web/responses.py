from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.modules.access.contract import Conflicting, Done, Limited, PartlyDone, Rejected, Unreachable


def done(result: Done | Rejected | Conflicting | Unreachable | PartlyDone) -> Response:
    match result:
        case Done():
            return Response(status_code=204)
        case _:
            refuse(result)


def refuse(result: Rejected | Conflicting | Limited | Unreachable | PartlyDone) -> None:
    """A call with lists that stopped part-way answers as its cause would, 503 or 422, in words that say some changes
    may have been made and that the same call may be sent again."""
    match result:
        case PartlyDone(reason, unreachable):
            raise HTTPException(503 if unreachable else 422, reason)
        case Rejected(reason):
            raise HTTPException(422, reason)
        case Conflicting(reason):
            raise HTTPException(409, reason)
        case Limited(retry_after):
            raise HTTPException(429, "Too many requests.", {"Retry-After": str(retry_after)})
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")


def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
    """Says what is wrong without sending the input back: bytes that are not text cannot be, and it may hold secrets."""
    problems = [{"loc": problem["loc"], "msg": problem["msg"], "type": problem["type"]} for problem in error.errors()]
    return JSONResponse({"detail": problems}, status_code=422)
