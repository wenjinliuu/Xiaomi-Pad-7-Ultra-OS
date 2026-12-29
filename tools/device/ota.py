"""Read-only inspection of four pinned OS3.0.306.0.WOXCNXM ranges via ota.sh.

No network, flashing or image export. Consistency with one observed payload
manifest is not proof of authenticity, installed version or runtime layout.
"""

import bz2
import lzma
import re
import subprocess
import zlib
from hashlib import sha256
from pathlib import Path
from struct import unpack_from

import libfdt
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

from reserved import inspect

INPUT = Path("/input")
META_SHA = "cb647af7ce067af6f5e4d736fd8e71775eea40fdf5bda31cc22e217e0b6e430a"
KERNEL = b"6.6.118-android15-8-gc44b714366cc-abogki519650608-4k"
O80 = b"XiaoMi,Xring_o1-o80-pad\0"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def manifest():
    # Only the fields needed from AOSP update_engine/update_metadata.proto.
    schema = descriptor_pb2.FileDescriptorProto(name="inventory.proto", syntax="proto2")
    types = descriptor_pb2.FieldDescriptorProto

    def add(name, *fields):
        message = schema.message_type.add(name=name)
        for number, key, kind in fields:
            repeated = key in ("partitions", "operations", "dst")
            field = message.field.add(number=number, name=key,
                                      label=types.LABEL_REPEATED if repeated else types.LABEL_OPTIONAL)
            if isinstance(kind, str):
                field.type, field.type_name = types.TYPE_MESSAGE, "." + kind
            else:
                field.type = kind

    u64 = types.TYPE_UINT64
    add("Extent", (1, "start", u64), (2, "blocks", u64))
    add("Info", (1, "size", u64), (2, "hash", types.TYPE_BYTES))
    add("Op", (1, "method", types.TYPE_UINT32), (2, "offset", u64), (3, "length", u64),
        (6, "dst", "Extent"), (8, "hash", types.TYPE_BYTES))
    add("Partition", (1, "name", types.TYPE_STRING), (7, "info", "Info"), (8, "operations", "Op"))
    add("Manifest", (3, "block_size", types.TYPE_UINT32), (13, "partitions", "Partition"))
    pool = descriptor_pool.DescriptorPool()
    pool.Add(schema)
    cls = message_factory.MessageFactory(pool).GetPrototype(pool.FindMessageTypeByName("Manifest"))

    raw = (INPUT / "bn.d.miui.com.meta").read_bytes()
    require(sha256(raw).hexdigest() == META_SHA, "unrecognized OTA prefix")
    props = dict(line.split("=", 1) for line in raw[69:791].decode().splitlines())
    require(props["pre-device"] == "jinghu" and props["ota-type"] == "AB", "wrong target")
    require(b"OS3.0.306.0.WOXCNXM" in raw and b".C11" not in raw, "unexpected build markers")
    print("OTA only:", props["pre-device"], props["post-build"], props["post-security-patch-level"])
    require(unpack_from(">4sQQI", raw, 5278) == (b"CrAU", 2, 280503, 267), "metadata bounds")
    data = cls.FromString(raw[5302:-267])
    parts = {p.name: p for p in data.partitions}
    require(len(parts) == len(data.partitions) == 38 and data.block_size == 4096, "manifest")
    return len(raw), parts


def partition(base, p):
    require(0 < p.info.size <= 96 << 20, "partition size")
    buf = bytearray()
    start = p.operations[0].offset
    cursor = start
    with (INPUT / (p.name + ".bin")).open("rb") as stream:
        for op in p.operations:
            require(op.offset == cursor and 0 < op.length <= 2 << 20, "source extent")
            require(len(op.dst) == 1 and op.dst[0].start * 4096 == len(buf), "destination extent")
            size = op.dst[0].blocks * 4096
            require(0 < size <= 2 << 20 and len(buf) + size <= p.info.size, "expansion limit")
            chunk = stream.read(op.length)
            require(len(chunk) == op.length and sha256(chunk).digest() == op.hash, "operation digest")
            cursor += op.length
            if op.method:
                require(op.method in (1, 8), "unsupported operation")
                decoder = bz2.BZ2Decompressor() if op.method == 1 else lzma.LZMADecompressor(memlimit=128 << 20)
                chunk = decoder.decompress(chunk, max_length=size + 1)
                require(decoder.eof and not decoder.unused_data, "incomplete or surplus data")
            require(len(chunk) == size, "short extent")
            buf.extend(chunk)
        require(not stream.read(1), "surplus bytes")
    require(len(buf) == p.info.size and sha256(buf).digest() == p.info.hash, "partition digest")
    require(b"OS3.0.306.0.WOXCNXM" in buf and b".C11" not in buf, "recheck build suffix")
    print(p.name, base + start, base + cursor - 1, len(p.operations), len(buf), p.info.hash.hex())
    return buf


def kernel(boot):
    require(boot[:8] == b"ANDROID!" and unpack_from("<I", boot, 40)[0] == 4, "boot format")
    size = unpack_from("<I", boot, 8)[0]
    require(0 < size <= len(boot) - 4096, "kernel bounds")
    image = boot[4096:4096 + size]
    versions = set(re.findall(rb"Linux version ([^ \x00]+)", image))
    require(versions == {KERNEL}, "kernel release differs from device report")
    require(image.count(b"IKCFG_ST") == 1, "kernel config")
    pos = image.index(b"IKCFG_ST") + 8
    decoder = zlib.decompressobj(31)
    config = decoder.decompress(image[pos:pos + (1 << 20)], 2 << 20)
    require(decoder.eof and decoder.unused_data.startswith(b"IKCFG_ED"), "IKCONFIG bounds")
    for key in (b"PSTORE", b"PSTORE_RAM", b"PSTORE_CONSOLE", b"PSTORE_PMSG"):
        require(b"CONFIG_" + key + b"=y" in config.splitlines(), "missing pstore option")
    print("kernel release matches:", KERNEL.decode(), "pstore RAM/console/pmsg built in")


def merged_tree(vendor, table):
    require(vendor[:8] == b"VNDRBOOT" and unpack_from("<II", vendor, 8) == (4, 4096), "vendor format")
    ramdisk = unpack_from("<I", vendor, 24)[0]
    header, size = unpack_from("<II", vendor, 2096)
    offset = 4096 + ((ramdisk + 4095) // 4096) * 4096
    require(header == 2128 and offset + size <= len(vendor), "base bounds")
    base = vendor[offset:offset + size]
    require(unpack_from(">II", base) == (0xd00dfeed, size), "expected one FDT")
    magic, total, head, stride, count, entries, _, version = unpack_from(">8I", table)
    require((magic, head, stride, count, version) == (0xd7b7ab1e, 32, 32, 8, 0), "dtbo format")
    index_end = entries + count * stride
    require(head <= entries and index_end <= total <= len(table), "dtbo table bounds")
    matches = []
    for i in range(count):
        length, start, ident = unpack_from(">3I", table, entries + i * stride)
        require(index_end <= start and start + length <= total and length >= 40, "overlay bounds")
        item = table[start:start + length]
        require(unpack_from(">II", item) == (0xd00dfeed, length), "overlay FDT")
        if O80 in item:
            matches.append((i, ident, item))
    require(len(matches) == 1, "ambiguous O80 overlay")
    i, ident, overlay = matches[0]
    # Paths are private sandbox tmpfs. No raw FDT leaves it.
    Path("base.dtb").write_bytes(base)
    Path("o80.dtbo").write_bytes(overlay)
    subprocess.run(["/tools/bin/fdtoverlay", "-i", "base.dtb", "-o", "merged.dtb", "o80.dtbo"],
                   timeout=10, check=True)
    merged = Path("merged.dtb").read_bytes()
    require(libfdt.FdtRo(merged).getprop(0, "compatible") == O80, "wrong target")
    print("overlay index/id:", i, hex(ident), "merged SHA-256:", sha256(merged).hexdigest())
    return merged


def check_layout(blob):
    layout = inspect(blob)
    total = sum(b - a for a, b in layout.ram)
    print("OTA RAM bytes:", total,
          "table/static/dynamic:", len(layout.table), len(layout.static), layout.dynamic_count)
    require((total, len(layout.table), len(layout.static), layout.dynamic_count)
            == (8 << 30, 0, 26, 10), "reassess OTA memory layout")
    fdt = libfdt.FdtRo(blob)
    node = fdt.path_offset("/reserved-memory/rsv_mem_pstore@a0000000")
    require(fdt.getprop(node, "compatible") == b"ramoops\0", "pstore type")
    base, size = unpack_from(">QQ", fdt.getprop(node, "reg"))
    require((base, base + size) in layout.static, "pstore not an active reservation")
    record, console, pmsg = (fdt.getprop(node, k + "-size").as_uint32()
                             for k in ("record", "console", "pmsg"))
    require(fdt.getprop(node, "ftrace-size", libfdt.QUIET_NOTFOUND) == -libfdt.NOTFOUND,
            "unexpected ftrace allocation")
    require((size, record, console, pmsg) == (1 << 20, 1 << 18, 1 << 19, 1 << 18), "pstore layout")
    # Linux v6.6 ramoops_probe: dmesg, console, pmsg, ftrace. No runtime claim.
    pmsg_range = (base + size - pmsg, base + size)
    dsc = Path("/src/jinghu.dsc").read_text()
    def pcd(key):
        value, = re.findall(r"PcdO1RamoopsConsole" + key + r"\|(0x[0-9a-fA-F]+)", dsc)
        return int(value, 16)
    log = pcd("Base")
    require((log, log + pcd("Size")) == pmsg_range, "reassess Mu log mapping")
    print("BLOCKED: unpatched Mu log overlaps predicted pmsg by", pmsg, "bytes. No live map or .C11 proof.")


if __name__ == "__main__":
    base, parts = manifest()
    kernel(partition(base, parts["boot"]))
    check_layout(merged_tree(partition(base, parts["vendor_boot"]), partition(base, parts["dtbo"])))
