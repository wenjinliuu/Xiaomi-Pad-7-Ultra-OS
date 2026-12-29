#!/usr/bin/env python3
"""Offline FW2 integration build & verifier for Xiaomi Pad 7 Ultra (jinghu).

Builds jinghuPkg with -D UNIXNU_ENABLE=1 (integrating UniXNUPkg + DarwinBootPkg
and SiliciumPkg SEC gSiliciumEntryArgHobGuid) in an offline Bubblewrap sandbox,
keeping board.toml example = true untouched and borrowing no other device's
hardware memory/partition parameters.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import subprocess
import tempfile
import tomllib
from pathlib import Path

from verify_gop import verify_gop
from verify_ramlog import verify_ramlog

WORK = Path("/work")
REPOS = Path("/fw-repos")
UPSTREAM = Path("/upstream")
H3_REPOS = Path("/h3-repos")
PATCHES = Path("/fw-patches")
CLANG_BIN_DIR = Path("/host/usr/lib/llvm-18/bin")

EXPECTED_REVS = {
    "Mu-Silicium": (REPOS / "Mu-Silicium", "2bd316644730847a2c6d16c828b1fa773701dcf3"),
    "mu_plus": (REPOS / "mu_plus", "b8d46c71610318e36a661819e1e3c0b8bdda413a"),
    "mu_oem_sample": (REPOS / "mu_oem_sample", "b70b4b7bb02c43bf9db2172dfb3ed0457e2361d6"),
    "mu_basecore": (REPOS / "mu_basecore", "cfb93724a06ff86ff5ba971413368a7809ee42a5"),
    "Mu-XringO1": (H3_REPOS / "Mu-XringO1", "d2056215c99dee6fc2facd9a0a2dd2490889603b"),
    "UniXNU": (H3_REPOS / "UniXNU", "ef97191f9624513d043f72de91f778d8e3f4f3d3"),
    "DarwinBoot": (H3_REPOS / "UniXNU/drivers/DarwinBoot", "28bf7aead2e1aa5db8433c58db5d3c9bad8bc71d"),
    "UniXNU-jinghu": (UPSTREAM, "8fd49e15ecb4f781c9b8ce299a19310d1e54d314"),
}

EXPECTED_SUBMODULES = {
    "BaseTools/Source/C/BrotliCompress/brotli": "e230f474b87134e8c6c85b630084c612057f253e",
    "MdeModulePkg/Library/BrotliCustomDecompressLib/brotli": "e230f474b87134e8c6c85b630084c612057f253e",
    "MdePkg/Library/BaseFdtLib/libfdt": "cfff805481bdea27f900c32698171286542b8d3c",
    "MdePkg/Library/MipiSysTLib/mipisyst": "370b5944c046bab043dd8b133727b2135af7747a",
    "SecurityPkg/DeviceSecurity/SpdmLib/libspdm": "f55cf6d48ec69b4ac60a63903e9c6a2cb0fd155d",
}

EXPECTED_MUPATCHES = (
    "AsmMacroLib.patch",
    "Auth-Service.patch",
    "Boot-Manager.patch",
    "Timer.patch",
    "Usb-Bus.patch",
)

FW_PATCHES = (
    "0001-o1acpidxe-cfb93724-nondiscoverable-api.patch",
    "0002-silicium-sec-entry-arg-hob.patch",
    "0003-jinghu-unixnu-darwinboot-fv.patch",
    "0005-jinghu-unixnu-disable-ramoops.patch",
    "0006-jinghu-gop-recovery.patch",
)

VERIFY_MODULES = (
    ("Sec", "EFI_BOOT_SERVICE_DRIVER"),
    ("UniXNU", "EFI_APPLICATION"),
    ("UniXNUDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("UniXNURamDiskDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("DarwinBoot", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1AcpiDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1FdtDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1GopDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1PmicKeyDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1UfsDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1AndroidBoot", "EFI_APPLICATION"),
    ("O1LinuxBoot", "EFI_APPLICATION"),
    ("BdsDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("SmBiosTableDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("PcdDxe", "EFI_BOOT_SERVICE_DRIVER"),
)

# DAEE82E6-8090-4E72-BFB9-78C13CD4E359 in UEFI little-endian GUID binary layout
ENTRY_ARG_HOB_GUID_LE = bytes.fromhex("e682eeda9080724ebfb978c13cd4e359")
# 0f0a492e-5a6a-49f6-a1bf-743c87ab1cfe (gUniXNULoaderProtocolGuid)
UNIXNU_LOADER_PROTO_GUID_LE = bytes.fromhex("2e490a0f6a5af649a1bf743c87ab1cfe")

FD_BASE = "0x100000000"
FD_SIZE = "0x400000"
FD_SIZE_BYTES = 0x400000
FD_BLOCKS = "0x400"


def git_out(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_revs_and_guard() -> None:
    print("=== 1. Offline SHA & guard verification ===")
    for name, (path, expected) in EXPECTED_REVS.items():
        got = git_out(path, "rev-parse", "HEAD")
        if got != expected:
            raise SystemExit(f"SHA mismatch for {name}: got {got}, expected {expected}")
        print(f"PIN {name} {got}")
    basecore = REPOS / "mu_basecore"
    for sub, expected in EXPECTED_SUBMODULES.items():
        got = git_out(basecore / sub, "rev-parse", "HEAD")
        if got != expected:
            raise SystemExit(f"Submodule SHA mismatch for {sub}: got {got}, expected {expected}")
        print(f"SUBMODULE {sub} {got}")
    board = tomllib.loads((UPSTREAM / "board.toml").read_text(encoding="utf-8"))
    if board["board"]["name"] != "jinghu" or board["board"]["example"] is not True:
        raise SystemExit("board.toml example guard must stay True")
    print("GUARD board.toml example=true preserved")


def assemble_and_patch(ws: Path, edk2: Path) -> None:
    print("=== 2. Assemble overlay workspace & apply pinned patches ===")
    for d in (ws, edk2):
        if d.exists():
            shutil.rmtree(d)
    shutil.copytree(REPOS / "Mu-Silicium", ws, symlinks=True)
    common = ws / "Common"
    common.mkdir(parents=True, exist_ok=True)
    for name, target in (("Mu", REPOS / "mu_plus"), ("Mu_OEM_Sample", REPOS / "mu_oem_sample")):
        link = common / name
        if link.is_symlink() or link.exists():
            if link.is_dir() and not link.is_symlink():
                shutil.rmtree(link)
            else:
                link.unlink()
        link.symlink_to(target)
    (ws / "Platforms/Xiaomi").mkdir(parents=True, exist_ok=True)
    (ws / "Silicon/Xring").mkdir(parents=True, exist_ok=True)
    shutil.copytree(H3_REPOS / "Mu-XringO1/Platforms/Xiaomi/jinghuPkg", ws / "Platforms/Xiaomi/jinghuPkg")
    shutil.copytree(H3_REPOS / "Mu-XringO1/Silicon/Xring/O1Pkg", ws / "Silicon/Xring/O1Pkg")
    for item in (H3_REPOS / "Mu-XringO1/BootShim").iterdir():
        shutil.copy2(item, ws / "BootShim" / item.name)
    shutil.copytree(REPOS / "mu_basecore", edk2, symlinks=True)

    for name in EXPECTED_MUPATCHES:
        subprocess.run(["git", "-C", str(edk2), "apply", str(ws / "Resources/MuPatches" / name)], check=True)
    print(f"MUPATCHES applied ({len(EXPECTED_MUPATCHES)}/{len(EXPECTED_MUPATCHES)})")

    for name in FW_PATCHES:
        p = PATCHES / name
        if not p.is_file():
            raise SystemExit(f"Missing firmware patch: {p}")
        subprocess.run(["patch", "-p1", "-d", str(ws)], input=p.read_bytes(), check=True, stdout=subprocess.DEVNULL)
        print(f"FWPATCH applied {name}")


def verify_bootshim(ws: Path) -> None:
    print("=== 3. Verify Mu-XringO1 BootShim.S ARM64 Linux Image header ===")
    with tempfile.TemporaryDirectory() as td:
        obj = Path(td) / "shim.o"
        raw = Path(td) / "shim.bin"
        subprocess.run([
            str(CLANG_BIN_DIR / "clang"),
            "--target=aarch64-none-elf",
            "-c",
            f"-DFD_BASE={FD_BASE}",
            f"-DFD_SIZE={FD_SIZE}",
            "-DREQUIRES_KERNEL_HEADER=1",
            str(ws / "BootShim/BootShim.S"),
            "-o",
            str(obj),
        ], check=True)
        subprocess.run([str(CLANG_BIN_DIR / "llvm-objcopy"), "-O", "binary", str(obj), str(raw)], check=True)
        nm = subprocess.check_output([str(CLANG_BIN_DIR / "llvm-nm"), "-n", str(obj)], text=True)
        payload_off = next(int(l.split()[0], 16) for l in nm.splitlines() if l.endswith(" _Payload"))
        data = raw.read_bytes()
        code0, _, text_off, img_size, flags = struct.unpack_from("<IIQQQ", data, 0)
        magic = data[56:60]
        if (len(data), payload_off, code0, text_off, img_size, flags, magic) != (
            4096, 4096, 0x91005A4D, 0, FD_SIZE_BYTES + 0x10000, 0xA, b"ARMd"
        ):
            raise SystemExit(f"Unexpected BootShim header: len={len(data)} off={payload_off} text={text_off:#x} img={img_size:#x}")
        print(f"BOOTSHIM_O1 len={len(data)} _Payload={payload_off} text_offset={text_off:#x} image_size={img_size:#x} magic=ARMd sha256={sha256_file(raw)}")


def build_and_verify(ws: Path, edk2: Path, jobs: int) -> None:
    logs = WORK / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    conf = WORK / "conf"
    conf.mkdir(parents=True, exist_ok=True)

    print(f"=== 4. Build BaseTools (-j{jobs}) ===")
    bt_env = dict(os.environ)
    bt_env["C_INCLUDE_PATH"] = "/host/usr/include"
    bt_env["LIBRARY_PATH"] = "/host/usr/lib/x86_64-linux-gnu"
    with (logs / "basetools.log").open("w", encoding="utf-8") as logf:
        subprocess.run(
            ["make", "-C", str(edk2 / "BaseTools/Source/C"), f"-j{jobs}"],
            env=bt_env,
            stdout=logf,
            stderr=subprocess.STDOUT,
            check=True,
        )
    for name in ("target", "tools_def", "build_rule"):
        shutil.copy2(edk2 / "BaseTools/Conf" / f"{name}.template", conf / f"{name}.txt")
    print("BASETOOLS OK")

    print(f"=== 5. Build jinghu.dsc -D UNIXNU_ENABLE=1 (CLANGPDB, -n {jobs}) ===")
    tools = edk2 / "BaseTools"
    env = dict(os.environ)
    env.update({
        "WORKSPACE": str(ws),
        "EDK_TOOLS_PATH": str(tools),
        "CONF_PATH": str(conf),
        "PACKAGES_PATH": ":".join([
            str(ws),
            str(H3_REPOS / "UniXNU/package"),
            str(H3_REPOS / "UniXNU/drivers/DarwinBoot"),
            str(edk2),
            str(ws / "Silicon/Xring"),
            str(ws / "Silicon/Silicium"),
            str(ws / "Common/Mu"),
            str(ws / "Common/Mu_OEM_Sample"),
            str(ws / "Platforms"),
            str(ws / "Platforms/Xiaomi"),
        ]),
        "PYTHON_COMMAND": "python3",
        "PYTHONHASHSEED": "0",
        "CLANG_BIN": str(CLANG_BIN_DIR) + "/",
        "SOURCE_DATE_EPOCH": git_out(REPOS / "Mu-Silicium", "log", "-1", "--format=%ct"),
        "PATH": f"{tools / 'BinWrappers/PosixLike'}:{tools / 'Source/C/bin'}:{env['PATH']}",
    })
    cmd = [
        "build",
        "-p",
        "Platforms/Xiaomi/jinghuPkg/jinghu.dsc",
        "-a",
        "AARCH64",
        "-b",
        "DEBUG",
        "-t",
        "CLANGPDB",
        "-n",
        str(jobs),
        "-D",
        "ENABLE_SECUREBOOT=0",
        "-D",
        "UNIXNU_ENABLE=1",
        "-D",
        f"FD_BASE={FD_BASE}",
        "-D",
        f"FD_SIZE={FD_SIZE}",
        "-D",
        f"FD_BLOCKS={FD_BLOCKS}",
    ]
    build_log = logs / "build-fw2.log"
    with build_log.open("w", encoding="utf-8") as logf:
        proc = subprocess.run(cmd, cwd=ws, env=env, stdout=logf, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        tail = "\n".join(build_log.read_text(encoding="utf-8", errors="replace").splitlines()[-60:])
        raise SystemExit(f"FW2 build failed (rc={proc.returncode}):\n{tail}")

    out_root = ws / "Build/jinghuPkg/DEBUG_CLANGPDB"
    verify_ramlog(ws, out_root / "AARCH64")
    verify_gop(ws, out_root / "AARCH64")
    fd = out_root / "FV/SILICIUM_UEFI.fd"
    fvmain = out_root / "FV/FVMAIN.Fv"
    if not fd.is_file() or fd.stat().st_size != FD_SIZE_BYTES:
        raise SystemExit(f"Unexpected FD output: {fd}")
    fd_head = fd.read_bytes()[:0x40]
    reset_insn = struct.unpack_from("<I", fd_head, 0)[0]
    if (reset_insn >> 26) != 0x05 or fd_head[0x28:0x2C] != b"_FVH":
        raise SystemExit(f"Invalid FD header: reset={reset_insn:#x} sig={fd_head[0x28:0x2C]!r}")
    print(f"ARTIFACT SILICIUM_UEFI.fd {fd.stat().st_size} reset={reset_insn:#010x} {sha256_file(fd)}")
    print(f"ARTIFACT FVMAIN.Fv {fvmain.stat().st_size} {sha256_file(fvmain)}")

    xref = (out_root / "FV/Guid.xref").read_text(encoding="utf-8", errors="replace")
    required_fv = (
        "Sec",
        "UniXNU",
        "UniXNUDxe",
        "UniXNURamDiskDxe",
        "DarwinBoot",
        "O1FdtDxe",
        "O1GopDxe",
        "O1PmicKeyDxe",
        "O1UfsDxe",
        "O1AcpiDxe",
        "O1AndroidBoot",
        "O1LinuxBoot",
        "DiskIoDxe",
        "PartitionDxe",
        "Fat",
        "EnglishDxe",
        "BdsDxe",
        "SmBiosTableDxe",
    )
    for mod in required_fv:
        if f" {mod}\n" not in xref:
            raise SystemExit(f"Missing module in FV Guid.xref: {mod}")
    print(f"FV_INTEGRATION OK ({len(required_fv)} required modules present in Guid.xref)")

    # Verify SEC HOB GUID & gSecEntryArg0, DarwinBoot symbols & protocol GUID, BDS decoupling
    sec_efi = out_root / "AARCH64/Sec.efi"
    sec_map = next((out_root / "AARCH64").glob("**/DEBUG/Sec.map")).read_text(errors="replace")
    if ENTRY_ARG_HOB_GUID_LE not in sec_efi.read_bytes() or " gSecEntryArg0" not in sec_map:
        raise SystemExit("Sec.efi missing gSiliciumEntryArgHobGuid or gSecEntryArg0")
    print("SEC_HOB OK (gSiliciumEntryArgHobGuid + gSecEntryArg0 verified)")

    db_efi = out_root / "AARCH64/DarwinBoot.efi"
    db_map = next((out_root / "AARCH64").glob("**/DEBUG/DarwinBoot.map")).read_text(errors="replace")
    if UNIXNU_LOADER_PROTO_GUID_LE not in db_efi.read_bytes():
        raise SystemExit("DarwinBoot.efi missing gUniXNULoaderProtocolGuid")
    for sym in ("DarwinEnter", "DarwinCurrentEl", "DarwinFlush"):
        if f" {sym}\n" not in db_map:
            raise SystemExit(f"DarwinBoot.map missing {sym}")
    print("DARWINBOOT_VERIFY OK (gUniXNULoaderProtocolGuid + DarwinEnter/DarwinCurrentEl/DarwinFlush)")

    bds_bytes = (out_root / "AARCH64/BdsDxe.efi").read_bytes()
    if b"XIAOMI PAD 7 ULTRA - MULTI BOOT" in bds_bytes:
        raise SystemExit("BdsDxe unexpectedly still links O1MultiBootMenuLib under UNIXNU_ENABLE=1")
    print("BDS_HANDOFF OK (PlatformBootManagerLibNull linked; O1MultiBootMenuLib decoupled)")

    for name, subsystem in VERIFY_MODULES:
        efi = out_root / "AARCH64" / f"{name}.efi"
        report = subprocess.check_output([str(CLANG_BIN_DIR / "llvm-readobj"), "--file-headers", str(efi)], text=True)
        for marker in (
            "IMAGE_FILE_MACHINE_ARM64 (0xAA64)",
            "Magic: 0x20B",
            f"IMAGE_SUBSYSTEM_{subsystem} ",
            "ImportTableSize: 0x0\n",
            "TimeDateStamp: 1970-01-01 00:00:00 (0x0)",
        ):
            if marker not in report:
                raise SystemExit(f"Unexpected PE32+ header in {name}.efi: missing {marker!r}")
        entry = int(re.search(r"AddressOfEntryPoint: (0x[0-9A-Fa-f]+)", report)[1], 16)
        link_maps = list((out_root / "AARCH64").glob(f"**/DEBUG/{name}.map"))
        if len(link_maps) != 1:
            raise SystemExit(f"Expected 1 link map for {name}, found {len(link_maps)}")
        entry_lines = [s for s in link_maps[0].read_text(errors="replace").splitlines() if s.endswith(" _ModuleEntryPoint")]
        if len(entry_lines) != 1 or int(entry_lines[0].split()[0], 16) != entry:
            raise SystemExit(f"Entry point mismatch for {name}: header={hex(entry)} map={entry_lines}")
        print(f"ARTIFACT {name}.efi {subsystem} {hex(entry)} {efi.stat().st_size} {sha256_file(efi)}")


def main() -> None:
    jobs = int(os.environ.get("JOBS", "2"))
    verify_revs_and_guard()
    ws = WORK / "uefi"
    edk2 = WORK / "edk2"
    assemble_and_patch(ws, edk2)
    verify_bootshim(ws)
    build_and_verify(ws, edk2, jobs)


if __name__ == "__main__":
    main()
