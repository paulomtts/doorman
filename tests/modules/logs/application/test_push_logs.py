"""Use case: an app's log shipper sends a batch of lines."""

import pytest

from app.modules.logs.contract import Invalid, Limited, PushLogs, Refused, Stored, TooLarge, Unreachable
from app.modules.logs.domain.batch import MOST_DATA_A_MINUTE, Batch
from tests.fakes.logs import FakeBatchReader, FakeSenders
from tests.modules.logs.application.helpers import a_quota, a_store, controller
from tests.modules.logs.builders import NOW_NS, a_batch, a_record, a_sender

BODY = b"batch"
TWO_LINES = {BODY: a_batch("one", "two")}
CUT_OFF = 1_000


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(batches=TWO_LINES), PushLogs("billing", BODY), Stored(2), id="a batch is stored"),
        pytest.param(
            dict(batches={BODY: a_batch(at=0)}),
            PushLogs("billing", BODY),
            Invalid("A line is dated more than an hour ago or more than five minutes ahead."),
            id="a line dated long ago is refused",
        ),
        pytest.param(dict(), PushLogs("billing", b"garbled"), Invalid("The batch cannot be read."), id="a batch that cannot be read"),
        pytest.param(dict(too_large={BODY}), PushLogs("billing", BODY), TooLarge(), id="a batch that unpacks too large"),
        pytest.param(dict(batches=TWO_LINES, store_down=True), PushLogs("billing", BODY), Unreachable(), id="the store is down"),
        pytest.param(
            dict(batches=TWO_LINES, store_refuses="Loki refused the batch."),
            PushLogs("billing", BODY),
            Invalid("Loki refused the batch."),
            id="a batch the store refuses for good is invalid",
        ),
        pytest.param(
            dict(batches=TWO_LINES, quota=a_quota(wait=30)),
            PushLogs("billing", BODY),
            Limited(30),
            id="a push past the app's data for the minute waits",
        ),
        pytest.param(
            dict(batches=TWO_LINES, senders={"billing": a_sender(disabled=True)}),
            PushLogs("billing", BODY),
            Refused(),
            id="a push from an app disabled since its token was checked is refused",
        ),
        pytest.param(
            dict(batches=TWO_LINES, senders={"billing": a_sender(cut_off=CUT_OFF)}),
            PushLogs("billing", BODY, issued_at=CUT_OFF),
            Refused(),
            id="a push on a token from the second of the app's cut-off is refused",
        ),
        pytest.param(
            dict(batches=TWO_LINES, senders={"billing": a_sender(cut_off=CUT_OFF)}),
            PushLogs("billing", BODY, issued_at=CUT_OFF + 1),
            Stored(2),
            id="a push on a token from after the cut-off is stored",
        ),
    ],
)
def test_push_logs(given, when, then):
    assert controller(**given).push(when) == then


def test_the_lines_are_stored_under_the_calling_app_s_name_only():
    store = a_store()
    claimed = {BODY: a_batch("one", labels={"app": "reports", "service": "api"})}
    controller(batches=claimed, store=store).push(PushLogs("billing", BODY))
    store.write.assert_called_once_with("billing", (a_record("one", at=NOW_NS),))


def test_nothing_is_stored_from_a_refused_or_an_empty_batch():
    store = a_store()
    pushed = controller(batches={BODY: a_batch(at=0), b"empty": Batch(())}, store=store)
    results = [pushed.push(PushLogs("billing", body)) for body in (BODY, b"empty")]
    assert results[1] == Stored(0) and store.write.call_count == 0


class DisabledWhileRead(FakeBatchReader):
    """The operator disables the app while its batch is unpacked and checked."""

    def __init__(self, batches, senders):
        super().__init__(batches)
        self._senders = senders

    def read(self, body, now):
        self._senders.senders["billing"] = a_sender(disabled=True)
        return super().read(body, now)


def test_a_disable_that_lands_while_the_batch_is_read_stops_it_before_it_is_stored():
    store, senders = a_store(), FakeSenders()
    pushed = controller(reader=DisabledWhileRead(TWO_LINES, senders), senders=senders, store=store)
    assert pushed.push(PushLogs("billing", BODY)) == Refused()
    assert store.write.call_count == 0


def test_the_data_counted_is_what_would_be_stored():
    quota = a_quota()
    controller(batches=TWO_LINES, quota=quota).push(PushLogs("billing", BODY))
    quota.take.assert_called_once_with("billing", len("one") + len("two") + 2 * len("serviceapi"), MOST_DATA_A_MINUTE)


def test_a_batch_past_the_data_limit_is_not_stored():
    store = a_store()
    controller(batches=TWO_LINES, quota=a_quota(wait=30), store=store).push(PushLogs("billing", BODY))
    assert store.write.call_count == 0


def test_an_empty_batch_counts_no_data():
    quota = a_quota()
    controller(batches={BODY: Batch(())}, quota=quota).push(PushLogs("billing", BODY))
    assert quota.take.call_count == 0
