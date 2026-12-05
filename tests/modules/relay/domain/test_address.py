import pytest

from app.modules.relay.domain.address import Address


@pytest.mark.parametrize(
    "ip, reachable",
    [
        pytest.param("127.0.0.1", False, id="loopback"),
        pytest.param("10.1.2.3", False, id="private, 10/8"),
        pytest.param("172.16.0.1", False, id="private, 172.16/12"),
        pytest.param("192.168.1.1", False, id="private, 192.168/16"),
        pytest.param("169.254.169.254", False, id="link-local, the cloud metadata address"),
        pytest.param("::1", False, id="IPv6 loopback"),
        pytest.param("fe80::1", False, id="IPv6 link-local"),
        pytest.param("fc00::1", False, id="IPv6 unique local"),
        pytest.param("0.0.0.0", False, id="unspecified"),
        pytest.param("::", False, id="IPv6 unspecified"),
        pytest.param("224.0.0.1", False, id="multicast"),
        pytest.param("240.0.0.1", False, id="reserved"),
        pytest.param("100.64.0.1", False, id="shared address space"),
        pytest.param("::ffff:127.0.0.1", False, id="loopback mapped into IPv6"),
        pytest.param("::ffff:10.0.0.5", False, id="private mapped into IPv6"),
        pytest.param("fe80::1%eth0", False, id="link-local with a zone"),
        pytest.param("not-an-ip", False, id="an address that does not parse"),
        pytest.param("", False, id="nothing"),
        pytest.param("93.184.216.34", True, id="a public IPv4 address"),
        pytest.param("2606:2800:220:1::1", True, id="a public IPv6 address"),
    ],
)
def test_reachable(ip, reachable):
    assert Address.reachable(ip) is reachable
