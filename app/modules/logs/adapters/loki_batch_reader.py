from app.modules.logs.domain.batch import MOST_BYTES, MOST_ENTRIES, MOST_STREAMS, Batch, Entry, Stream
from app.modules.logs.domain.errors import BatchInvalid, BatchTooLarge
from app.platform.loki import PushError, PushTooLarge, decode_push


class LokiBatchReader:
    """Reads Loki's push protocol, which is what Alloy sends; whatever else the request holds is not read."""

    def read(self, body: bytes, now: int) -> Batch:
        try:
            streams = decode_push(body, MOST_BYTES, MOST_STREAMS, MOST_ENTRIES, lambda at, line: Entry(at, line).check(now))
        except PushTooLarge as error:
            raise BatchTooLarge(str(error)) from None
        except PushError as error:
            raise BatchInvalid(f"The batch is not Loki's push protocol: {error}") from None
        return Batch(tuple(Stream(stream.labels, tuple(Entry(entry.at, entry.line) for entry in stream.entries)) for stream in streams))
