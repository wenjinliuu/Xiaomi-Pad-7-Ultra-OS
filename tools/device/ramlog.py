"""D0 host model. The DBGC ring is Mu's format, the stage markers are synthetic."""

import re
import struct

HEADER = struct.Struct("<III")  # signature, next write offset, valid byte count
SIGNATURE = 0x43474244
STAGES = (b"UEFI", b"DarwinBoot", b"XNU")


def chronological(region: bytes) -> bytes:
    """Decode a complete, quiescent O1RamLogLib buffer, oldest byte first."""
    capacity = len(region) - HEADER.size
    if capacity <= 0:
        raise ValueError("missing ring data")
    signature, start, size = HEADER.unpack_from(region)
    if signature != SIGNATURE or start >= capacity or size > capacity:
        raise ValueError("invalid DBGC header")
    data = region[HEADER.size:]
    if size < capacity:
        if start != size:
            raise ValueError("inconsistent partial ring")
        return data[:size]
    return data[start:] + data[:start]


def observed(region: bytes, attempt: bytes) -> tuple[bytes, ...]:
    """Return the contiguous prefix for an independently supplied, unique attempt ID.

    Each synthetic record includes both newline delimiters. Drop the possibly torn
    first and last fragments. Do not infer an ID from whatever happened to survive.
    """
    if not re.fullmatch(rb"[0-9a-f]{8}", attempt):
        raise ValueError("invalid attempt ID")
    count = 0
    for line in chronological(region).split(b"\n")[1:-1]:
        if not line.startswith(b"D0 "):
            continue
        fields = line.split(b" ")
        if len(fields) != 4 or not re.fullmatch(rb"[0-9a-f]{8}", fields[1]):
            raise ValueError("malformed marker")
        _, run, sequence, stage = fields
        if run != attempt:
            if count:
                raise ValueError("mixed attempts")
            continue
        if (count and stage == STAGES[count - 1] and sequence == str(count).encode()):
            continue  # consecutive retransmission of the last observation
        if count == len(STAGES) or (sequence, stage) != (str(count + 1).encode(), STAGES[count]):
            raise ValueError("missing or out-of-order stage")
        count += 1
    return STAGES[:count]
