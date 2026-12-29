"""Check that the driver tested by tools/device/gop.sh reached the AArch64 build."""

from hashlib import sha256
from pathlib import Path


def verify_gop(ws: Path, arch: Path) -> None:
    driver = Path("O1Pkg/Drivers/O1GopDxe")
    src = ws / "Silicon/Xring" / driver / "O1GopDxe.c"
    if sha256(src.read_bytes()).hexdigest() != "e2211fb8d943ac75a31ddc8c133a70e53270a3be44fac3220a7efa47af9c95dc":
        raise SystemExit("GOP source differs from D0 replay")
    module = arch / driver / "O1GopDxe"
    enabled = [p for p in arch.glob("**/OUTPUT/*.inf")
               if "-DJINGHU_GOP_RECOVERY" in p.read_text().split()]
    if enabled != [module / "OUTPUT/O1GopDxe.inf"]:
        raise SystemExit(f"Unexpected GOP recovery scope: {enabled}")
    symbols = (module / "DEBUG/O1GopDxe.map").read_text().split()
    for name in ("mWriteSequence", "mLastAttempt", "mTimerFailed", "mConsecutiveFailures"):
        if name not in symbols:
            raise SystemExit(f"O1GopDxe missing recovery state: {name}")
    print("GOP_GUARD OK (pinned O1GopDxe only, bounded command-mode recovery)")
