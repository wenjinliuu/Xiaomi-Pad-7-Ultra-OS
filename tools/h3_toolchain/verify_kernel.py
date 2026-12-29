"""Read a linked jinghu Mach-O without executing it or requiring Apple tools."""
import hashlib
from pathlib import Path
import struct
import sys


def require(condition, message):
    if not condition:
        raise SystemExit(f"Kernel verification failed: {message}")


def verify(image):
    data = image.read_bytes()

    def read(fmt, pos):
        return struct.unpack_from("<" + fmt, data, pos)

    magic, cpu, subtype, kind, count, length, flags, _ = read("8I", 0)
    require((magic, cpu, subtype & 255, kind) == (0xfeedfacf, 0x100000c, 2, 2), "arm64e MH_EXECUTE")
    require(flags & 1, "MH_NOUNDEFS")
    sections = {}
    pc = symtab = deployment = None
    pos = 32
    for _ in range(count):
        cmd, size = read("II", pos)
        require(size >= 8 and pos + size <= 32 + length <= len(data), "load command size")
        if cmd == 0x19:  # LC_SEGMENT_64
            prot, nsects = read("II", pos + 60)
            require(72 + nsects * 80 <= size, "section table")
            for index in range(nsects):
                start = pos + 72 + 80 * index
                name, segment, addr, span, offset = read("16s16sQQI", start)
                section_type = read("I", start + 64)[0] & 0xff
                key = (segment.rstrip(b"\0"), name.rstrip(b"\0"))
                sections[key] = (addr, span, offset, section_type, prot)
        elif cmd == 2:  # LC_SYMTAB
            symtab = read("4I", pos + 8)
        elif cmd == 5:  # LC_UNIXTHREAD
            require(size >= 288 and read("II", pos + 8) == (6, 68), "ARM_THREAD_STATE64")
            pc = read("Q", pos + 16 + 32 * 8)[0]
        elif cmd == 0x32:  # LC_BUILD_VERSION
            deployment = read("III", pos + 8)
        pos += size
    require(pos == 32 + length and symtab and pc, "missing symbol table or entry")
    require(deployment == (2, 27 << 16, 27 << 16), "iOS platform, minimum and SDK 27.0")
    text, span, _, _, prot = sections[b"__TEXT_EXEC", b"__text"]
    require(prot & 4 and text <= pc < text + span, "entry outside executable code")
    require(sections[b"__TEXT", b"__thread_starts"][1] > 0, "empty threaded starts")

    offset, count, strings, size = symtab
    require(offset + 16 * count <= len(data) and strings + size <= len(data), "symbol table size")
    symbols = {}
    for index in range(count):
        name, symbol_type, _, _, addr = read("IBBHQ", offset + index * 16)
        if symbol_type & 0xe0:  # N_STAB debug records
            continue
        begin = strings + name
        symbol = data[begin:data.index(b"\0", begin, strings + size)]
        require(symbol_type & 0x0e, f"undefined symbol {symbol!r}")
        symbols[symbol] = addr
    require(symbols.get(b"__start") == pc, "PC differs from __start")
    # A bootstrap image has the same CPU type and entry, but lacks these archive members.
    for symbol in (b"__ZN13ArmDTPlatform9metaClassE", b"__ZN6ArmCpu5startEP9IOService",
                   b"_source_pthread_bootstrap"):
        require(symbol in symbols, f"missing final archive symbol {symbol!r}")
    require(not {b"_native_exit_trace", b"_arm64_platform_sleep_hook"}.intersection(symbols),
            "unexpected optional provider")

    # These are linked initial values only. No claim about state after boot.
    for symbol, expected in ((b"_native_owner_root_accepted", 0),
                             (b"_native_owner_root_mount_device", 0xffffffff),
                             (b"_native_gpu_addon_stage", 0)):
        addr = symbols[symbol]
        for (segment, name), (base, span, offset, kind, _) in sections.items():
            if segment == b"__DATA" and base <= addr <= base + span - 4:
                value = 0 if kind == 1 else read("I", offset + addr - base)[0]  # S_ZEROFILL
                require(value == expected, symbol.decode())
                print(symbol.decode(), name.decode(), hex(value))
                break
        else:
            raise SystemExit(f"Missing data section for {symbol!r}")
    print("arm64e MH_EXECUTE", len(data), "pc", hex(pc), "sha256", hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify_kernel.py <mach.development.bcm2837.unstripped>")
    verify(Path(sys.argv[1]))
