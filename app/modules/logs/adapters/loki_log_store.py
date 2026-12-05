from app.modules.logs.domain.batch import Record
from app.modules.logs.domain.errors import BatchInvalid
from app.platform.loki import Loki, LokiRefused


class LokiLogStore:
    """One stream per app, labelled with its name alone; everything else about a line is kept as its structured metadata."""

    def __init__(self, loki: Loki):
        self._loki = loki

    def write(self, app: str, records: tuple[Record, ...]) -> None:
        values = [[str(record.at), record.line, dict(record.details)] for record in records]
        try:
            self._loki.push([{"stream": {"app": app}, "values": values}])
        except LokiRefused as error:
            raise BatchInvalid(
                f"The log store refused the batch ({error}) and would refuse it again: a line may be dated more than an hour"
                " before the newest line it holds for the app, or break one of its limits."
            ) from None
