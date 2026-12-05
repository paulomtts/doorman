import pytest

from app.kernel.errors import Unavailable
from app.modules.access.application.logic.changes import MOST_CHANGES, bounded, part_way
from app.modules.access.domain.errors import PART_WAY, Interrupted, NotMember, TooManyChanges


def test_a_call_makes_at_most_a_hundred_changes():
    bounded(MOST_CHANGES)
    with pytest.raises(TooManyChanges):
        bounded(MOST_CHANGES + 1)


def fail(error: Exception, done: list[str] | None, writing: bool = False) -> Exception:
    try:
        with part_way(done, writing):
            raise error
    except Exception as raised:
        return raised
    raise AssertionError("part_way swallowed the error")


@pytest.mark.parametrize(
    "error, done, interrupted",
    [
        pytest.param(Unavailable(), [], True, id="a dependency that failed may have acted, even on the first entry"),
        pytest.param(NotMember(), [], False, id="a refusal before any change stays a refusal"),
        pytest.param(NotMember(), ["a"], True, id="a refusal after a change says some were made"),
        pytest.param(KeyError("x"), [], False, id="any other error before any change is left as it is"),
        pytest.param(KeyError("x"), ["a"], True, id="any other error after a change says some were made"),
    ],
)
def test_a_failure_part_way_says_some_changes_may_have_been_made(error, done, interrupted):
    raised = fail(error, done)
    assert isinstance(raised, Interrupted) is interrupted
    if interrupted:
        assert (raised.done, raised.reason.endswith(PART_WAY)) == (tuple(done), True)
    else:
        assert raised is error


@pytest.mark.parametrize(
    "error, done, interrupted",
    [
        pytest.param(KeyError("x"), [], True, id="any error once a write was begun says some may have been made"),
        pytest.param(NotMember(), [], True, id="a refusal once a write was begun says some may have been made"),
        pytest.param(KeyError("x"), None, False, id="a call without lists leaves every error as it is"),
        pytest.param(Unavailable(), None, False, id="a call without lists leaves a dependency's failure as it is"),
    ],
)
def test_a_failure_once_a_write_was_begun_says_some_changes_may_have_been_made(error, done, interrupted):
    raised = fail(error, done, writing=True)
    assert isinstance(raised, Interrupted) is interrupted
    if interrupted:
        assert (raised.done, raised.reason.endswith(PART_WAY)) == (tuple(done), True)
    else:
        assert raised is error


def test_the_reason_keeps_the_cause_and_an_interruption_is_not_wrapped_twice():
    inner = Interrupted(NotMember(), ("a",))
    assert fail(inner, ["a", "b"]) is inner
    assert inner.reason.startswith("The person is not a member of the app.")
    assert isinstance(fail(KeyError("x"), ["a"]).cause, Unavailable)
