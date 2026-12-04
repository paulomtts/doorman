from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.modules.access.contract import Done, Rejected, Unreachable


def done(result: Done | Rejected | Unreachable) -> Response:
    match result:
        case Done():
            return Response(status_code=204)
        case _:
            refuse(result)


def refuse(result: Rejected | Unreachable) -> None:
    match result:
        case Rejected(reason):
            raise HTTPException(422, reason)
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")


def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
    """Says what is wrong without sending the input back: bytes that are not text cannot be, and it may hold secrets."""
    problems = [{"loc": problem["loc"], "msg": problem["msg"], "type": problem["type"]} for problem in error.errors()]
    return JSONResponse({"detail": problems}, status_code=422)
