"""Build guard for the jinghu DEBUG UniXNU profile (D0, patch 0005)."""

from hashlib import sha256
from pathlib import Path
import re

WRITER_SHA = "3d10996c90b7513aca5428ccc703a9c28287948521d7065d8d88311e685ad077"


def check_values(path: Path) -> None:
    text = path.read_text()
    for field in ("Base", "Size"):
        key = f"_PCD_VALUE_PcdO1RamoopsConsole{field}"
        values = re.findall(rf"^#define\s+{key}\s+(.+)$", text, re.M)
        if len(values) != 1 or not re.fullmatch(r"(?:0x)?0+(?:U|ULL)?", values[0].strip()):
            raise SystemExit(f"{path}: expected one disabled {key}, got {values!r}")


def verify_ramlog(ws: Path, arch: Path) -> None:
    # A library AutoGen.h alone does not prove each module's FixedAtBuild values.
    src = ws / "Silicon/Xring/O1Pkg/Library/O1RamLogLib/O1RamLogLib.c"
    if sha256(src.read_bytes()).hexdigest() != WRITER_SHA:
        raise SystemExit("Re-audit O1RamLogLib before using its zero-PCD early returns")
    check_values(arch / "O1Pkg/Library/O1RamLogLib/O1RamLogLib/DEBUG/AutoGen.h")
    lists = sorted(arch.glob("**/OUTPUT/static_library_files.lst"))
    images = set()
    for libraries in lists:
        module = libraries.parent.parent
        if not any(line.endswith("/O1RamLogLib.lib") for line in libraries.read_text().splitlines()):
            raise SystemExit(f"Unexpected serial backend in {module}")
        check_values(module / "DEBUG/AutoGen.c")
        outputs = list(libraries.parent.glob("*.efi"))
        if len(outputs) != 1:
            raise SystemExit(f"Expected one linked EFI in {module}")
        name = outputs[0].stem
        images.add(name)
        # These entry points and constants fold away with the pinned LTO build.
        # Symbol absence is a regression check, not the proof of non-access.
        link_map = (module / "DEBUG" / f"{name}.map").read_text()
        if re.search(r"\b(?:SerialPortInitialize|SerialPortWrite|_gPcd_FixedAtBuild_PcdO1RamoopsConsole(?:Base|Size))\b", link_map):
            raise SystemExit(f"Review surviving serial symbols in {name}")
    if (len(images) != 57 or len(lists) != len(images)
            or images != {image.stem for image in arch.glob("*.efi")}
            or not {"Sec", "UniXNU", "DarwinBoot", "O1GopDxe"} <= images):
        raise SystemExit("Incomplete or changed jinghu module inventory")
    print(f"RAMLOG_GUARD OK ({len(images)} modules: base=0 size=0; persistent serial output disabled)")
