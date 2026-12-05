"""Snappy's block format, the compression Loki's push protocol uses: https://github.com/google/snappy/blob/main/format_description.txt"""


class SnappyError(ValueError):
    pass


class SnappyTooLarge(SnappyError):
    pass


def decompress(data: bytes, most: int) -> bytes:
    """Refuses, before unpacking anything, a block that says it unpacks to more than `most` bytes, and stops at once a block
    that tries to unpack to more than it said."""
    size, at = _varint(data, 0)
    if size > most:
        raise SnappyTooLarge(f"The block unpacks to {size} bytes, more than {most}.")
    out = bytearray()
    while at < len(data):
        tag, kind = data[at], data[at] & 3
        at += 1
        if kind == 0:
            length = tag >> 2
            if length >= 60:
                extra = length - 59
                length = int.from_bytes(_take(data, at, extra), "little")
                at += extra
            length += 1
            _check_room(out, length, size)
            out += _take(data, at, length)
            at += length
            continue
        if kind == 1:
            length, offset = 4 + ((tag >> 2) & 7), ((tag >> 5) << 8) | _take(data, at, 1)[0]
            at += 1
        else:
            width = 2 if kind == 2 else 4
            length, offset = (tag >> 2) + 1, int.from_bytes(_take(data, at, width), "little")
            at += width
        if not 0 < offset <= len(out):
            raise SnappyError("A copy points outside what was unpacked.")
        _check_room(out, length, size)
        start = len(out) - offset
        while length > 0:
            piece = out[start : start + min(length, len(out) - start)]
            out += piece
            length -= len(piece)
    if len(out) != size:
        raise SnappyError("The block unpacks to another size than it says.")
    return bytes(out)


def _varint(data: bytes, at: int) -> tuple[int, int]:
    value = 0
    for shift in range(0, 35, 7):
        byte = _take(data, at, 1)[0]
        value |= (byte & 0x7F) << shift
        at += 1
        if not byte & 0x80:
            return value, at
    raise SnappyError("The length is not a valid varint.")


def _take(data: bytes, at: int, length: int) -> bytes:
    if at + length > len(data):
        raise SnappyError("The block ends early.")
    return data[at : at + length]


def _check_room(out: bytearray, length: int, size: int) -> None:
    if len(out) + length > size:
        raise SnappyError("The block unpacks to more than it says.")
