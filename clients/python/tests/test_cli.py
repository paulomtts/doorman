"""`doorman register`, `update`, `issue-token` and `invite`: the secret goes to `.env`, never to the screen; only a
registration token, which an operator issues to hand on, is shown."""

import functools
import io
import stat
import sys
import types
import uuid

import httpx
import pytest
from conftest import DOORMAN, OTHER_USER, PASSWORD, REALM, SECRET, USER

from doorman_client import Operator
from doorman_client.cli import main

APP = """
import cli_server
from doorman_client import Definition, Doorman

doorman = Doorman(
    Definition("billing", redirect_uris=["https://billing.example.com/callback"], resources={"invoice": ["view"]}),
    doorman_url="{doorman}",
    realm_url="{realm}",
    transport=cli_server.transport(),
)
"""


@pytest.fixture
def app(server, tmp_path, monkeypatch) -> str:
    """A module in the current folder that holds a `Doorman`, as an app's own code would."""
    name = f"app_{uuid.uuid4().hex}"
    (tmp_path / f"{name}.py").write_text(APP.replace("{doorman}", DOORMAN).replace("{realm}", REALM))
    monkeypatch.setitem(sys.modules, "cli_server", types.SimpleNamespace(transport=server.transport))
    server.on("POST", "/apps", httpx.Response(201, json={"client_id": "billing", "client_secret": "fresh-secret-9999"}))
    return f"{name}:doorman"


def run(*argv: str) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), out=out, err=err)
    return code, out.getvalue() + err.getvalue()


def test_register_writes_the_secret_to_env_for_the_owner_only(app, server, tmp_path):
    (tmp_path / ".env").write_text("APP_NAME=billing\n# kept\nOTHER=1")
    code, shown = run("register", app, "--token", "one-time-token")
    env = tmp_path / ".env"
    assert code == 0
    assert env.read_text() == "APP_NAME=billing\n# kept\nOTHER=1\nDOORMAN_CLIENT_SECRET=fresh-secret-9999\n"
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    assert "fresh-secret-9999" not in shown
    assert "one-time-token" not in shown
    assert "billing" in shown
    assert ".env" in shown
    assert server.to_doorman()[-1].headers["authorization"] == "Bearer one-time-token"


def test_register_makes_a_new_env(app, tmp_path):
    assert run("register", app, "--token", "t")[0] == 0
    assert (tmp_path / ".env").read_text() == "DOORMAN_CLIENT_SECRET=fresh-secret-9999\n"
    assert stat.S_IMODE((tmp_path / ".env").stat().st_mode) == 0o600


def test_register_writes_where_it_is_told(app, tmp_path):
    assert run("register", app, "--token", "t", "--env-file", "config/app.env")[0] == 1
    (tmp_path / "config").mkdir()
    assert run("register", app, "--token", "t", "--env-file", "config/app.env")[0] == 0
    assert "fresh-secret-9999" in (tmp_path / "config" / "app.env").read_text()


@pytest.mark.parametrize(
    "existing",
    [
        pytest.param("DOORMAN_CLIENT_SECRET=old\n", id="a secret"),
        pytest.param("export DOORMAN_CLIENT_SECRET = 'old'\n", id="an exported, quoted secret"),
    ],
)
def test_register_refuses_when_env_has_a_secret(app, server, tmp_path, existing):
    (tmp_path / ".env").write_text(existing)
    code, shown = run("register", app, "--token", "t")
    assert (code, server.sent) == (1, [])
    assert "already" in shown
    assert "remove that line" in shown
    assert "old" not in shown
    assert (tmp_path / ".env").read_text() == existing


def test_register_takes_the_token_from_the_environment_or_asks(app, server, monkeypatch):
    monkeypatch.setenv("DOORMAN_REGISTRATION_TOKEN", "from-env")
    assert run("register", app)[0] == 0
    assert server.to_doorman()[-1].headers["authorization"] == "Bearer from-env"


def test_register_asks_for_the_token_without_echo(app, server, monkeypatch, tmp_path):
    monkeypatch.setattr("doorman_client.cli.getpass", lambda prompt: "typed-token")
    assert run("register", app)[0] == 0
    assert server.to_doorman()[-1].headers["authorization"] == "Bearer typed-token"


def test_a_refused_registration_writes_nothing_and_shows_no_token(app, server, tmp_path):
    server.on(
        "POST",
        "/apps",
        httpx.Response(401, json={"detail": "The registration token is invalid, used, expired, or issued for another name."}),
    )
    code, shown = run("register", app, "--token", "one-time-token")
    assert (code, (tmp_path / ".env").exists()) == (1, False)
    assert "401" in shown
    assert "one-time-token" not in shown


def test_update_sends_the_definition_with_the_secret_from_env(app, server, tmp_path):
    (tmp_path / ".env").write_text(f"DOORMAN_CLIENT_SECRET={SECRET}\n")
    code, shown = run("update", app)
    assert code == 0
    assert SECRET not in shown
    assert server.to_doorman()[-1].method == "PUT"
    assert server.to_doorman()[-1].json["resource_types"] == {"invoice": ["view"]}
    assert server.to_keycloak("/token")[0].form["client_secret"] == SECRET


@pytest.mark.parametrize(
    "target, said",
    [
        pytest.param("no_such_module:doorman", "cannot import", id="a missing module"),
        pytest.param("conftest:nothing", "has no", id="a missing name"),
        pytest.param("conftest:SECRET", "not a Doorman", id="something else"),
        pytest.param("conftest", "module:object", id="no object named"),
    ],
)
def test_a_wrong_target_is_explained(target, said):
    code, shown = run("update", target)
    assert code == 2
    assert said in shown


def test_a_definition_is_needed_to_register(server, tmp_path, monkeypatch):
    (tmp_path / "bare.py").write_text("from doorman_client import Doorman\ndoorman = Doorman(client_id='billing')\n")
    monkeypatch.delitem(sys.modules, "bare", raising=False)
    code, shown = run("register", "bare:doorman", "--token", "t")
    assert code == 2
    assert "Definition" in shown


@pytest.fixture
def operator_server(server, monkeypatch):
    """`doorman issue-token` signs in against Keycloak and doorman answered in memory."""
    monkeypatch.setattr(
        "doorman_client.cli.Operator", functools.partial(Operator, doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())
    )
    issued = {"token": "one-time-registration-token", "expires_at": "2026-12-06T10:00:00Z"}
    server.on("POST", "/registration-tokens", httpx.Response(201, json=issued))
    return server


def test_issue_token_signs_in_from_the_environment_and_shows_only_the_token(operator_server, monkeypatch):
    monkeypatch.setenv("DOORMAN_OPERATOR", "ops")
    monkeypatch.setenv("DOORMAN_OPERATOR_PASSWORD", PASSWORD)
    code, shown = run("issue-token", "billing")
    assert code == 0
    assert "one-time-registration-token" in shown
    assert "billing" in shown
    assert "2026-12-06" in shown
    assert PASSWORD not in shown
    assert operator_server.to_keycloak("/token")[0].form["password"] == PASSWORD
    assert operator_server.to_doorman()[-1].json == {"name": "billing"}


def test_issue_token_asks_for_what_the_environment_lacks_and_the_password_without_echo(operator_server, monkeypatch):
    asked = []
    monkeypatch.setattr("doorman_client.cli.input", lambda prompt: asked.append(prompt) or "ops", raising=False)
    monkeypatch.setattr("doorman_client.cli.getpass", lambda prompt: asked.append(prompt) or "typed-password")
    code, shown = run("issue-token", "billing")
    assert (code, len(asked)) == (0, 2)
    assert "typed-password" not in shown
    assert operator_server.to_keycloak("/token")[0].form["username"] == "ops"


def test_issue_token_takes_no_password_on_the_command_line():
    with pytest.raises(SystemExit):
        main(["issue-token", "billing", "--password", "secret"], out=io.StringIO(), err=io.StringIO())


def test_issue_token_refused_says_why_without_the_password(operator_server, monkeypatch):
    monkeypatch.setenv("DOORMAN_OPERATOR", "ops")
    monkeypatch.setenv("DOORMAN_OPERATOR_PASSWORD", PASSWORD)
    operator_server.on("POST", "/registration-tokens", httpx.Response(409, json={"detail": "That app name is already taken."}))
    code, shown = run("issue-token", "billing")
    assert (code, "already taken" in shown, PASSWORD in shown) == (1, True, False)


def test_invite_sends_every_address_in_one_call_and_shows_each_user_id(app, server, tmp_path):
    (tmp_path / ".env").write_text(f"DOORMAN_CLIENT_SECRET={SECRET}\n")
    answer = {"user_ids": {"ana@example.com": USER, "bo@example.com": OTHER_USER}}
    server.on("POST", "/invitations", httpx.Response(200, json=answer))
    code, shown = run("invite", app, "ana@example.com", "bo@example.com", "--role", "viewer", "--role", "editor")
    assert code == 0
    assert server.to_doorman()[-1].json == {"email": ["ana@example.com", "bo@example.com"], "roles": ["viewer", "editor"]}
    assert f"ana@example.com {USER}" in shown
    assert f"bo@example.com {OTHER_USER}" in shown
    assert SECRET not in shown


def test_invite_refused_says_why(app, server, tmp_path):
    (tmp_path / ".env").write_text(f"DOORMAN_CLIENT_SECRET={SECRET}\n")
    server.on("POST", "/invitations", httpx.Response(422, json={"detail": "The app has no role: boss."}))
    code, shown = run("invite", app, "ana@example.com", "--role", "boss")
    assert (code, "no role: boss" in shown, SECRET in shown) == (1, True, False)


@pytest.mark.parametrize(
    "given, said",
    [
        pytest.param([f"a{n}@example.com" for n in range(101)], "at most 100", id="over a hundred addresses"),
        pytest.param(["ana@example.com", "--role", ""], "role", id="an empty role"),
        pytest.param(["ana@example.com", "--role", "a/b"], "role", id="a role that is no name"),
    ],
)
def test_invite_given_what_doorman_could_not_take_is_a_usage_error(app, server, tmp_path, given, said):
    (tmp_path / ".env").write_text(f"DOORMAN_CLIENT_SECRET={SECRET}\n")
    code, shown = run("invite", app, *given)
    assert (code, said in shown, "Traceback" in shown, server.to_doorman()) == (2, True, False, [])


def test_invite_needs_an_address():
    with pytest.raises(SystemExit):
        main(["invite", "app:doorman"], out=io.StringIO(), err=io.StringIO())
