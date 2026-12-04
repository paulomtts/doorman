import pytest


@pytest.mark.parametrize(
    "content",
    [pytest.param(b"\xff\xfe", id="bytes that are not text"), pytest.param(b"s3cret", id="text that is not JSON")],
)
def test_a_refused_body_is_explained_without_being_sent_back(client, content):
    page = client().post("/apps", content=content, headers={"Content-Type": "text/plain"})
    assert page.json()["detail"][0]["msg"] and "s3cret" not in page.text
