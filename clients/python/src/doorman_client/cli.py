"""The `doorman` command, for an app's developer and doorman's operator.

    uv run doorman issue-token notes
    uv run doorman register myapp.main:doorman
    uv run doorman update myapp.main:doorman
    uv run doorman invite myapp.main:doorman ana@example.com bo@example.com --role editor

`issue-token` signs in as an operator, with `DOORMAN_OPERATOR` and `DOORMAN_OPERATOR_PASSWORD` from the environment or
`.env`, asking for what is missing (the password without echo; there is no option for it), and shows a one-time
registration token for the app named: showing it is its purpose, to hand it to the app's developer. `register` sends
the app's `Definition` with that token and writes the secret doorman returns to `.env`, readable only by its owner; the
secret is never shown. Without `--token`, the token is read from `DOORMAN_REGISTRATION_TOKEN`, else asked for without
echo. `update` sends the definition again, as the app. `invite` invites every address given, in one call, as the app,
and shows each address with its user ID.
"""

import argparse
import asyncio
import importlib
import os
import secrets
import sys
from collections.abc import Sequence
from getpass import getpass
from pathlib import Path
from typing import TextIO

from doorman_client.client import Doorman
from doorman_client.definition import Registration, RegistrationToken
from doorman_client.errors import DoormanError
from doorman_client.operator import Operator
from doorman_client.settings import SECRET, Settings, read_env_file

USAGE_ERROR, REFUSED = 2, 1


class Usage(Exception):
    """The command was given something it cannot use."""


def main(argv: Sequence[str] | None = None, *, out: TextIO | None = None, err: TextIO | None = None) -> int:
    """Runs the command and returns its exit status: 0 done, 1 refused or failed, 2 used wrongly."""
    out, err = out or sys.stdout, err or sys.stderr
    parser = argparse.ArgumentParser(prog="doorman", description="Register, update and use an app on doorman.")
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("register", help="register the app and write its secret to .env")
    register.add_argument("target", help="where the app's Doorman is, as module:object, for example myapp.main:doorman")
    register.add_argument("--token", help="the operator's one-time registration token")
    register.add_argument("--env-file", default=".env", help="the file the secret is written to (default: .env)")
    update = commands.add_parser("update", help="send the app's definition to doorman again")
    update.add_argument("target", help="where the app's Doorman is, as module:object")
    update.add_argument("--env-file", default=".env", help="the file the secret is read from (default: .env)")
    issue = commands.add_parser("issue-token", help="as an operator, show a one-time registration token for an app")
    issue.add_argument("name", help="the app's name, as its Definition names it")
    issue.add_argument("--env-file", default=".env", help="a file DOORMAN_OPERATOR and its password may be read from (default: .env)")
    invite = commands.add_parser("invite", help="invite people to the app, as the app")
    invite.add_argument("target", help="where the app's Doorman is, as module:object")
    invite.add_argument("emails", nargs="+", metavar="email", help="an address to invite; give several to invite them in one call")
    invite.add_argument("--role", action="append", default=[], dest="roles", help="an app-wide role each person gets; repeat for more")
    invite.add_argument("--env-file", default=".env", help="the file the secret is read from (default: .env)")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "issue-token":
            return issue_token(arguments.name, arguments.env_file, out, err)
        doorman = load(arguments.target)
        if arguments.command == "register":
            return register_app(doorman, Path(arguments.env_file), arguments.token, out, err)
        if arguments.command == "invite":
            return invite_people(doorman, Path(arguments.env_file), arguments.emails, arguments.roles, out, err)
        return update_app(doorman, Path(arguments.env_file), out, err)
    except Usage as error:
        err.write(f"doorman: {error}\n")
        return USAGE_ERROR


def run() -> None:
    """The console script's entry point."""
    sys.exit(main())


def load(target: str) -> Doorman:
    """The `Doorman` at `module:object`, imported with the current folder on the path, as `uvicorn` does."""
    module_name, _, attribute = target.partition(":")
    if not module_name or not attribute:
        raise Usage(f"name the app's Doorman as module:object, for example myapp.main:doorman (got {target!r}).")
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())
    try:
        found: object = importlib.import_module(module_name)
    except ImportError as error:
        raise Usage(f"cannot import {module_name!r}: {error}") from error
    except Exception as error:
        raise Usage(f"importing {module_name!r} failed: {type(error).__name__}: {error}") from error
    for name in attribute.split("."):
        if not hasattr(found, name):
            raise Usage(f"{module_name!r} has no {attribute!r}.")
        found = getattr(found, name)
    if not isinstance(found, Doorman):
        raise Usage(f"{target} is not a Doorman.")
    return found


def register_app(doorman: Doorman, env_file: Path, token: str | None, out: TextIO, err: TextIO) -> int:
    """Registers, then writes the secret. Everything that could stop the write is checked first, since doorman shows
    the secret only once."""
    if doorman.definition.code is None:
        raise Usage("registering needs a Definition: make the Doorman with one.")
    if SECRET in read_env_file(env_file):
        err.write(
            f"doorman: {env_file} already has {SECRET}: the app is registered already. Nothing was sent. If doorman no "
            f"longer knows the app, remove that line from {env_file} and run this again.\n"
        )
        return REFUSED
    if not env_file.parent.is_dir() or not os.access(env_file.parent, os.W_OK):
        err.write(f"doorman: cannot write to {env_file.parent}/. Nothing was sent.\n")
        return REFUSED
    token = token or os.environ.get("DOORMAN_REGISTRATION_TOKEN") or getpass("Registration token: ")
    try:
        registration = asyncio.run(_register(doorman, token))
    except DoormanError as error:
        err.write(f"doorman: registration refused: {error}\n")
        return REFUSED
    try:
        add_secret(env_file, registration.client_secret)
    except OSError as error:
        err.write(
            f"doorman: '{registration.client_id}' is registered, but {env_file} could not be written ({error.strerror}). "
            "The secret was not shown: ask the operator to renew it.\n"
        )
        return REFUSED
    out.write(f"Registered '{registration.client_id}'. Its secret is in {env_file}, readable only by you; keep that file out of git.\n")
    return 0


def update_app(doorman: Doorman, env_file: Path, out: TextIO, err: TextIO) -> int:
    """Sends the definition as the app, with its secret from the environment or `env_file`."""
    if doorman.definition.code is None:
        raise Usage("updating needs a Definition: make the Doorman with one.")
    if not doorman.has_secret and (secret := read_env_file(env_file).get(SECRET)):
        doorman.use_secret(secret)
    try:
        asyncio.run(_update(doorman))
    except DoormanError as error:
        err.write(f"doorman: update refused: {error}\n")
        return REFUSED
    out.write(f"Updated '{doorman.client_id}' on doorman.\n")
    return 0


def issue_token(name: str, env_file: str, out: TextIO, err: TextIO) -> int:
    """Signs in as the operator and shows the token: on the screen is where it is meant to go. The password is never
    shown, and is read only from the environment, `env_file` or a prompt without echo."""
    settings = Settings(env_file)
    username = settings.get("DOORMAN_OPERATOR") or input("Operator: ").strip()
    password = settings.get("DOORMAN_OPERATOR_PASSWORD") or getpass(f"Password for {username}: ")
    try:
        issued = asyncio.run(_issue(Operator(username, password, env_file=env_file), name))
    except DoormanError as error:
        err.write(f"doorman: no token issued: {error}\n")
        return REFUSED
    when = issued.expires_at.strftime("%Y-%m-%d %H:%M %Z").strip()
    out.write(f"A one-time token that registers '{issued.name}', until {when}:\n\n{issued.token}\n\n")
    out.write("Hand it to the app's developer, who runs `doorman register <module:object>` and pastes it when asked.\n")
    return 0


def invite_people(doorman: Doorman, env_file: Path, emails: Sequence[str], roles: Sequence[str], out: TextIO, err: TextIO) -> int:
    """Invites every address in one call, as the app, with its secret from the environment or `env_file`."""
    if not doorman.has_secret and (secret := read_env_file(env_file).get(SECRET)):
        doorman.use_secret(secret)
    try:
        invited = asyncio.run(_invite(doorman, list(emails), list(roles)))
    except ValueError as error:
        raise Usage(str(error)) from None
    except DoormanError as error:
        err.write(f"doorman: invitation refused: {error}\n")
        return REFUSED
    for email, user in invited.items():
        out.write(f"{email} {user}\n")
    out.write(f"Invited {len(invited)} to '{doorman.client_id}'. A new account is emailed a link to set its password.\n")
    return 0


def add_secret(env_file: Path, secret: str) -> None:
    """Adds `DOORMAN_CLIENT_SECRET` to `env_file`, every other line kept, and leaves the file readable and writable by
    its owner only. The file is replaced at once: it is never seen half written or readable by others."""
    lines = env_file.read_text().splitlines() if env_file.exists() else []
    text = "".join(f"{line}\n" for line in [*lines, f"{SECRET}={secret}"])
    temporary = env_file.with_name(f".{env_file.name}.{secrets.token_hex(6)}")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, env_file)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


async def _register(doorman: Doorman, token: str) -> Registration:
    try:
        return await doorman.register(token)
    finally:
        await doorman.aclose()


async def _issue(operator: Operator, name: str) -> RegistrationToken:
    try:
        return await operator.issue_token(name)
    finally:
        await operator.aclose()


async def _invite(doorman: Doorman, emails: list[str], roles: list[str]) -> dict[str, str]:
    try:
        return await doorman.members.invite(emails, roles)
    finally:
        await doorman.aclose()


async def _update(doorman: Doorman) -> None:
    try:
        await doorman.definition.update()
    finally:
        await doorman.aclose()
