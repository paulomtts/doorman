"""Endpoints, accepts and publishes: written short in code, sent in doorman's shape, compared as doorman stores them."""

from doorman_client import Accept, Definition, Endpoint

SHOP = Definition(
    name="shop",
    redirect_uris=["https://shop.example/callback"],
    endpoints={"jobs": "https://shop.example/hooks/jobs", "billing": Endpoint("https://shop.example/hooks/billing", pace="hooks")},
    accepts={"print-label": "jobs", "refund": Accept("jobs", from_apps=["billing"])},
    publishes={"order-shipped": ["crm", "billing"]},
)
WIRE = {
    "endpoints": {
        "billing": {"url": "https://shop.example/hooks/billing", "pace": "hooks"},
        "jobs": {"url": "https://shop.example/hooks/jobs", "pace": None},
    },
    "accepts": {"print-label": {"endpoint": "jobs", "from_apps": []}, "refund": {"endpoint": "jobs", "from_apps": ["billing"]}},
    "publishes": {"order-shipped": ["billing", "crm"]},
}


def test_the_spec_example_goes_out_in_doormans_shape():
    body = SHOP.to_json()
    assert {part: body[part] for part in WIRE} == WIRE


def test_a_url_and_an_endpoint_name_are_made_whole():
    assert (SHOP.endpoints["jobs"], SHOP.accepts["print-label"]) == (Endpoint("https://shop.example/hooks/jobs"), Accept("jobs"))


def test_what_is_read_back_equals_the_code():
    assert Definition.from_json(SHOP.to_json()) == SHOP


def test_the_order_of_lists_does_not_count():
    reordered = Definition(
        name="shop",
        redirect_uris=["https://shop.example/callback"],
        endpoints={"billing": Endpoint("https://shop.example/hooks/billing", "hooks"), "jobs": Endpoint("https://shop.example/hooks/jobs")},
        accepts={"refund": Accept("jobs", ("billing",)), "print-label": Accept("jobs")},
        publishes={"order-shipped": ("billing", "crm")},
    )
    assert reordered == SHOP


def test_each_part_counts_when_compared():
    base = dict(name="shop", redirect_uris=["https://shop.example/callback"])
    assert SHOP != Definition(**base, endpoints=SHOP.endpoints, accepts=SHOP.accepts)
    more = {**SHOP.endpoints, "more": "https://shop.example/more"}
    assert SHOP != Definition(**base, endpoints=more, accepts=SHOP.accepts, publishes=SHOP.publishes)
    assert SHOP != Definition(**base, endpoints=SHOP.endpoints, accepts={"refund": Accept("jobs", ["crm"])}, publishes=SHOP.publishes)
    assert Endpoint("https://shop.example/h", "hooks") != Endpoint("https://shop.example/h")


def test_empty_parts_are_not_sent_and_read_back_empty():
    plain = Definition(name="shop")
    assert {"endpoints", "accepts", "publishes"} & set(plain.to_json()) == set()
    assert Definition.from_json({"name": "shop", "endpoints": {}, "accepts": {}, "publishes": {}}) == plain
