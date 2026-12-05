import ipaddress

GLOBAL_UNICAST = ipaddress.ip_network("2000::/3")
"""The only IPv6 block handed out as globally routable unicast."""
SPECIAL = tuple(
    ipaddress.ip_network(block)
    for block in (
        "192.0.0.0/24",
        "192.0.2.0/24",
        "192.88.99.0/24",
        "198.18.0.0/15",
        "198.51.100.0/24",
        "203.0.113.0/24",
        "2001::/23",
        "2001:db8::/32",
        "2002::/16",
        "3ffe::/16",
        "3fff::/20",
    )
)
"""Blocks of the IANA special-purpose registries that lie inside what is otherwise routable, refused whatever Python's
flags say of them: IETF protocol assignments (Teredo, ORCHID and anycast services among them), documentation,
benchmarking, 6to4 and its relay, and the returned 6bone block."""


class Address:
    """Where a delivery may be sent."""

    @staticmethod
    def reachable(ip: str) -> bool:
        """Whether an address is globally routable unicast: an IPv6 address must lie in `2000::/3`, and neither family in
        a special-purpose block (`SPECIAL`), nor be loopback, private, link-local, unspecified, multicast, reserved or
        shared. An IPv4 address mapped into IPv6 is judged as itself; so anything else outside `2000::/3`, such as
        site-local `fec0::/10`, a NAT64 or IPv4-compatible address, is refused. False for anything that does not parse
        as an address."""
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            return False
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        if isinstance(address, ipaddress.IPv6Address) and address not in GLOBAL_UNICAST:
            return False
        if any(address in block for block in SPECIAL if block.version == address.version):
            return False
        inner = address.is_loopback or address.is_private or address.is_link_local or address.is_unspecified
        return address.is_global and not (inner or address.is_multicast or address.is_reserved)
