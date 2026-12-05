"""`doorman.definition`: the app's definition as doorman holds it."""

from doorman_client.definition import Definition
from doorman_client.transport import AppCalls, json_of


class Definitions:
    """Reads and changes what doorman holds for the app. doorman is never changed by itself: only `update`, or
    `doorman update` on the command line, sends the code's definition, so an old copy of the app cannot undo a newer
    one."""

    def __init__(self, calls: AppCalls, code: Definition | None):
        self._calls, self._code = calls, code

    @property
    def code(self) -> Definition | None:
        """The definition in the code: the one the `Doorman` was made with."""
        return self._code

    async def read(self) -> Definition:
        """What the app last registered or updated successfully."""
        return Definition.from_json(json_of(await self._calls.call("GET", "/apps/self")))

    async def update(self, definition: Definition | None = None) -> None:
        """Sends `definition`, by default the one this `Doorman` was made with. doorman refuses (`409`) to take away
        a role someone holds or a type an item has."""
        chosen = definition or self._code
        if chosen is None:
            raise ValueError("No definition to send: give one, or make the Doorman with one.")
        await self._calls.call("PUT", "/apps/self", json=chosen.to_json())

    async def matches(self) -> bool:
        """Whether doorman holds the same definition as the code."""
        if self._code is None:
            raise ValueError("This Doorman was made without a definition.")
        return await self.read() == self._code
