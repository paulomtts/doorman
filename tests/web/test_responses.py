import pytest


@pytest.mark.parametrize(
    "content",
    [pytest.param(b"\xff\xfe", id="bytes that are not text"), pytest.param(b"s3cret", id="text that is not JSON")],
)
def test_a_refused_body_is_explained_without_being_sent_back(client, content):
    page = client().post("/apps", content=content, headers={"Content-Type": "text/plain"})
    assert page.json()["detail"][0]["msg"] and "s3cret" not in page.text


def test_a_refusal_naming_text_that_cannot_be_sent_names_it_escaped(client):
    body = '{"name": "billing", "redirect_uris": [], "roles": {"\\ud800": 7}}'
    page = client().post("/apps", content=body, headers={"Content-Type": "application/json"})
    assert ["body", "roles", "\ufffd" * 3] in [problem["loc"] for problem in page.json()["detail"]]
