"""Offline cross-check of the H0 main RAM window. Never produces a board config."""

from dataclasses import dataclass
from struct import unpack_from

import libfdt

# Comparison policy from O1DynamicRam.h at d2056215, not measured addresses.
BANK = 0x100000000
MAIN = 0x10C000000
TAIL = 8192
LIMIT = 1 << 64


@dataclass(frozen=True)
class Layout:
    ram: tuple[tuple[int, int], ...]
    table: tuple[tuple[int, int], ...]
    static: tuple[tuple[int, int], ...]
    dynamic_count: int

    def main_end(self) -> int:
        """Exclusive H0-compatible bound. Unresolved allocations prevent a verdict."""
        if self.dynamic_count:
            raise ValueError("unresolved dynamic reservations")
        ends = [end for start, end in self.ram if start == BANK]
        if len(ends) != 1 or not 1 << 30 <= ends[0] - BANK <= 16 << 30:
            raise ValueError("missing or unsupported bank")
        end = ends[0] - TAIL
        for lo, hi in self.table + self.static:
            if lo <= MAIN < hi:
                raise ValueError("reservation covers main start")
            if lo > MAIN:
                end = min(end, lo)
        end &= ~4095
        if end <= MAIN + (256 << 20):
            raise ValueError("insufficient continuous main RAM")
        return end


def interval(base, size):
    if not size or base + size >= LIMIT:
        raise ValueError("empty or overflowing range")
    return base, base + size


def inspect(blob: bytes) -> Layout:
    if not 40 <= len(blob) <= 4 << 20 or unpack_from(">I", blob, 4)[0] != len(blob):
        raise ValueError("invalid FDT size")
    libfdt.check_err(libfdt.fdt_check_full(bytearray(blob), len(blob)))
    tree = libfdt.FdtRo(blob)

    def prop(node, name):
        value = tree.getprop(node, name, libfdt.QUIET_NOTFOUND)
        return None if value == -libfdt.NOTFOUND else bytes(value)

    def children(parent):
        node = tree.first_subnode(parent, libfdt.QUIET_NOTFOUND)
        while node >= 0:
            yield node
            node = tree.next_subnode(node, libfdt.QUIET_NOTFOUND)

    def enabled(node):
        status = prop(node, "status")
        if status == b"disabled\0":
            return False
        if status not in (None, b"okay\0", b"ok\0"):
            raise ValueError("unknown node status")
        return True

    def widths(node):
        values = []
        for key in ("#address-cells", "#size-cells"):
            value = prop(node, key)
            if value not in (b"\0\0\0\1", b"\0\0\0\2"):
                raise ValueError("unsupported cell count")
            values.append(4 * int.from_bytes(value, "big"))
        return tuple(values)

    address, size = widths(0)

    def ranges(raw):
        step = address + size
        if not raw or len(raw) % step:
            raise ValueError("invalid reg array")
        for i in range(0, len(raw), step):
            yield interval(int.from_bytes(raw[i:i + address], "big"),
                           int.from_bytes(raw[i + address:i + step], "big"))

    # libfdt stops at size == 0. Require a real (0, 0) terminator before structure.
    struct_off, _, table_off = unpack_from(">III", blob, 8)
    count = tree.num_mem_rsv()
    last = table_off + 16 * count
    if (table_off < 40 or table_off % 8 or last + 16 > struct_off
            or blob[last:last + 16] != bytes(16)):
        raise ValueError("bad reservation table")
    table = []
    for index in range(count):
        rc, base, length = tree.get_mem_rsv(index)
        libfdt.check_err(rc)
        table.append(interval(base, length))

    ram, static = [], []
    dynamic = 0
    parents = []
    for node in children(0):
        name = tree.get_name(node)
        if name.split("@")[0] == "reserved-memory":
            parents.append(node)
        elif name.split("@")[0] == "memory" or prop(node, "device_type") == b"memory\0":
            if enabled(node):
                ram.extend(ranges(prop(node, "reg")))
    ram.sort()
    if not ram or any(a[1] > b[0] for a, b in zip(ram, ram[1:])):
        raise ValueError("missing or overlapping RAM")
    if len(parents) != 1 or not enabled(parents[0]):
        raise ValueError("need one active reserved-memory node")
    parent = parents[0]
    if widths(parent) != (address, size) or prop(parent, "ranges") != b"":
        raise ValueError("unsupported reserved-memory mapping")
    for node in children(parent):
        if not enabled(node):
            continue
        if prop(node, "no-map") is not None and prop(node, "reusable") is not None:
            raise ValueError("incompatible reservation flags")
        reg = prop(node, "reg")
        if reg is not None:
            static.extend(ranges(reg))
        elif prop(node, "size") is not None:
            dynamic += 1
        else:
            raise ValueError("reservation without reg or size")
    return Layout(tuple(ram), tuple(table), tuple(static), dynamic)
