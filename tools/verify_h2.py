"""Independently inspect the pinned H2 build without executing target binaries."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from struct import unpack_from

TOUCH = ("jh_frame", "jh_spi", "jh_info")
PROBE = "window probe topology strings fdt fdt_ro fdt_check".split()
FIRMWARE = (
    "DarwinBoot Entry UniXNU UniXNURamDiskDxe Boot Config Font FontOcLike "
    "Inject Kext Logo Main Menu Slice Toml Ui UiOcLike Volume"
).split()


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def check_probe(data):
    require(data[:2] == b"MZ", "Missing DOS header")
    pe = unpack_from("<I", data, 60)[0]
    signature, machine, count = unpack_from("<4sHH", data, pe)
    require((signature, machine) == (b"PE\0\0", 0xAA64), "Expected ARM64 PE")
    size = unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    require(size >= 160 and unpack_from("<H", data, opt)[0] == 0x20B, "Expected PE32+")
    require(unpack_from("<H", data, opt + 68)[0] == 10, "Expected EFI application")
    entry = unpack_from("<I", data, opt + 16)[0]
    # PE32+ data directories 1 and 5 are imports and base relocations.
    require(unpack_from("<I", data, opt + 108)[0] >= 6, "Missing PE directories")
    require(unpack_from("<II", data, opt + 120) == (0, 0), "Unexpected imports")
    reloc, length = unpack_from("<II", data, opt + 152)
    code_ok = reloc_ok = False
    for i in range(count):
        section = opt + size + i * 40
        virtual, rva, raw, offset = unpack_from("<4I", data, section + 8)
        flags = unpack_from("<I", data, section + 36)[0]
        require(offset + raw <= len(data), "Truncated PE section")
        end = rva + min(virtual, raw)
        if flags & 0x20000000 and 0 < rva <= entry < end:
            code_ok = True
        if 0 < rva <= reloc and length >= 8 and reloc + length <= end:
            reloc_ok = True
    require(code_ok and reloc_ok, "Invalid entry point or relocation directory")
    return entry


def verify(build):
    result = json.loads((build / "results.json").read_bytes())
    require((result["status"], result["mode"], result["scope"]) ==
            ("passed", "cross", "offline-only"), "Expected a passed offline cross run")
    config = result["configuration"]
    require(config["name"] == "jinghu" and config["example_guard"] is True, "Board guard")
    require(all(result[k] is False for k in ("device_booted", "flashable", "xnu_linked")),
            "Unexpected scope")
    cross = result["cross"]
    firmware = cross["upstream_efi"]
    require(firmware["linked"] is False and firmware["hardware_integration_verified"] is False
            and firmware["arm64_coff_objects"] == len(FIRMWARE), "Unexpected firmware report")
    hashes = {}

    def read(name):
        data = (build / name).read_bytes()
        hashes[name] = hashlib.sha256(data).hexdigest()
        return data

    archive = "libJinghuTouch.a"
    require(read(archive).startswith(b"!<arch>\n"), "Expected a regular ar archive")
    members = subprocess.check_output(["ar", "t", archive], cwd=build, text=True).splitlines()
    names = [f"{name}.arm64e.o" for name in TOUCH]
    require([m for m in members if m != "__.SYMDEF"] == names, "Unexpected archive members")
    for name in names:
        obj = read(name)
        require(unpack_from("<4I", obj) == (0xFEEDFACF, 0x100000C, 2, 1), f"arm64e: {name}")
        require(subprocess.check_output(["ar", "p", archive, name], cwd=build) == obj,
                f"Archive mismatch: {name}")
    for name in TOUCH:
        elf = read(f"{name}.elf.o")
        require(elf[:6] == b"\x7fELF\x02\x01" and unpack_from("<HH", elf, 16) == (1, 183),
                f"AArch64 ELF: {name}")

    for folder, units in (("", PROBE), ("efi-objects/", FIRMWARE)):
        for unit in units:
            name = f"{folder}{unit}.obj"
            obj = read(name)
            machine, sections, optional = unpack_from("<HH12xH", obj)
            require(machine == 0xAA64 and sections and not optional
                    and 20 + 40 * sections <= len(obj), f"ARM64 COFF: {name}")

    image = read("jinghu-probe.efi")
    entry = check_probe(image)
    require(len(image) == cross["probe"]["bytes"], "EFI size differs from report")
    print(f"ARM64 EFI entry RVA {entry:#x}, {len(image)} bytes")
    for path, digest in sorted(hashes.items()):
        print(f"{digest}  {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    verify(parser.parse_args().build)
