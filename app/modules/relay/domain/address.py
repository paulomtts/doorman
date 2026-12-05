import ipaddress


class Address:
    """Where a delivery may be sent."""

    @staticmethod
    def reachable(ip: str) -> bool:
        """Whether an address is one on the internet: not loopback, private, link-local, unspecified, multicast, reserved
        or shared, nor one of those written as IPv6. An IPv4 address mapped into IPv6 is judged as itself; any address
        under a NAT64 or 6to4 prefix, or written IPv4-compatible, is refused, whatever it carries. False for anything
        that does not parse as an address."""
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            return False
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        inner = address.is_loopback or address.is_private or address.is_link_local or address.is_unspecified
        return address.is_global and not (inner or address.is_multicast or address.is_reserved)
