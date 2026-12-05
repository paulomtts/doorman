import json
from unittest.mock import Mock

import httpx
import pytest

from app.kernel.errors import Unavailable
from app.modules.logs.adapters.loki_log_store import LokiLogStore
from app.modules.logs.domain.errors import BatchInvalid
from app.platform.loki import Loki
from tests.modules.logs.builders import NOW_NS, a_record


def test_an_app_s_lines_go_to_one_stream_named_for_it_with_their_details_beside_them():
    loki = Mock(spec=Loki)
    LokiLogStore(loki).write("billing", (a_record("one"), a_record("two", details={})))
    loki.push.assert_called_once_with(
        [{"stream": {"app": "billing"}, "values": [[str(NOW_NS), "one", {"service": "api"}], [str(NOW_NS), "two", {}]]}]
    )


def answering(status=204, error=None, sent=None):
    def handle(request):
        if error:
            raise error
        (sent if sent is not None else []).append((request.url, json.loads(request.content)))
        return httpx.Response(status, text="entry for stream '{app=\"billing\"}' has secret line")

    return Loki(httpx.Client(transport=httpx.MockTransport(handle)), "http://loki:3100")


@pytest.mark.parametrize(
    "loki, error",
    [
        pytest.param(answering(429), Unavailable, id="Loki is over its limits, for now"),
        pytest.param(answering(500), Unavailable, id="Loki fails"),
        pytest.param(answering(error=httpx.ConnectError("down")), Unavailable, id="Loki does not answer"),
        pytest.param(answering(400), BatchInvalid, id="Loki refuses the lines for good"),
        pytest.param(answering(413), BatchInvalid, id="Loki finds the batch too large"),
    ],
)
def test_a_push_loki_does_not_take_is_refused_as_loki_says_and_its_lines_are_not_logged(loki, error, caplog):
    with pytest.raises(error) as raised:
        LokiLogStore(loki).write("billing", (a_record("secret line"),))
    assert "secret" not in caplog.text + str(raised.value.args)


def test_a_push_is_sent_to_loki_as_json():
    sent = []
    LokiLogStore(answering(sent=sent)).write("billing", (a_record(),))
    assert sent == [
        (
            "http://loki:3100/loki/api/v1/push",
            {"streams": [{"stream": {"app": "billing"}, "values": [[str(NOW_NS), "started", {"service": "api"}]]}]},
        )
    ]
