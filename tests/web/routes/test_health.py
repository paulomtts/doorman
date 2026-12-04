def test_health_says_ok(client):
    assert client().get("/health").json() == {"status": "ok"}
