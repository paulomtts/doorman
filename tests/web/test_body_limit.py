import base64
import json
from unittest.mock import Mock

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from app.web.body_limit import MOST_BODY, TOO_LARGE, BodyLimit


def a_web(token_check):
    web = FastAPI()
    web.add_middleware(BodyLimit)

    @web.post("/anything")
    async def anything(request: Request, checked: None = Depends(lambda: token_check())) -> dict[str, int]:
        return {"read": len(await request.body())}

    @web.post("/logs")
    async def logs(request: Request) -> dict[str, int]:
        return {"read": len(await request.body())}

    return TestClient(web)


def chunks(size, piece=8192):
    while size > 0:
        yield b"x" * min(piece, size)
        size -= piece


@pytest.mark.parametrize(
    "send",
    [
        pytest.param(lambda web: web.post("/anything", content=b"x" * (MOST_BODY + 1)), id="a Content-Length over the limit"),
        pytest.param(lambda web: web.post("/anything", content=chunks(MOST_BODY + 1)), id="chunks adding up to more"),
        pytest.param(lambda web: web.post("/anything", content=b"{}", headers={"Content-Length": "abc"}), id="a length not a number"),
    ],
)
def test_a_body_over_256_kib_is_refused_before_the_token_is_checked(send):
    token_check = Mock()
    page = send(a_web(token_check))
    assert (page.status_code, page.json(), token_check.called) == (413, {"detail": TOO_LARGE}, False)


@pytest.mark.parametrize(
    "content",
    [pytest.param(b"x" * MOST_BODY, id="exactly the limit"), pytest.param(chunks(MOST_BODY), id="the limit in chunks")],
)
def test_a_body_up_to_the_limit_reaches_the_route_whole(content):
    page = a_web(Mock()).post("/anything", content=content)
    assert page.json() == {"read": MOST_BODY}


def test_logs_keep_their_own_larger_limit():
    page = a_web(Mock()).post("/logs", content=b"x" * (MOST_BODY + 1))
    assert page.json() == {"read": MOST_BODY + 1}


def the_largest_definition():
    types = {f"t{n:02}" + "t" * 27: [f"a{m}" + "a" * 28 for m in range(10)] for n in range(20)}
    permissions = [f"{kind}:{action}" for kind, actions in types.items() for action in actions]
    roles = {f"r{n:02}" + "r" * 27: [permissions[(n * 14 + k) % 200] for k in range(13 + (n < 10))] for n in range(30)}
    logo = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + bytes(36_856)).decode()
    branding = {"title": "\U0001d505" * 60, "logo": logo, "accent": "#7e57c2", "welcome": "\U0001d505" * 200}
    return {
        "name": "w" * 40,
        "redirect_uris": [f"https://{'h' * 230}.example.com/{n:02}" for n in range(20)],
        "resource_types": types,
        "roles": roles,
        "home_url": "https://" + "h" * 247,
        "branding": branding,
    }


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(the_largest_definition(), id="a definition at every limit, logo included"),
        pytest.param({"email": ["a" * 64 + "@" + "d" * 189 for _ in range(100)], "roles": ["r" * 255] * 100}, id="a hundred invitations"),
        pytest.param({"user_ids": ["00000000-0000-0000-0000-000000000000"] * 100, "roles": ["r" * 255] * 100}, id="a hundred grants"),
        pytest.param({"ids": ["i" * 128] * 100, "owner": "00000000-0000-0000-0000-000000000000", "role": "r" * 255}, id="a hundred items"),
    ],
)
def test_the_largest_bodies_a_call_may_send_fit(body):
    assert len(json.dumps(body).encode()) < MOST_BODY // 2
