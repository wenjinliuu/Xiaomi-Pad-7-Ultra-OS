#!/usr/bin/env python3
"""Offline firmware preflight and build-blocker verifier for Xiaomi Pad 7 Ultra (jinghu, FW1).

Executed inside the offline Bubblewrap sandbox by tools/firmware/run.sh.
Never modifies read-only upstream repositories, never clears example = true,
never runs --full, and never claims M2 completion (stock Mu-XringO1 FD does
not include UniXNUPkg or DarwinBootPkg).
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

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

VERIFY_MODULES = (
    ("Sec", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1AcpiDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1FdtDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1GopDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1PmicKeyDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1UfsDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("O1AndroidBoot", "EFI_APPLICATION"),
    ("O1LinuxBoot", "EFI_APPLICATION"),
    ("BdsDxe", "EFI_BOOT_SERVICE_DRIVER"),
    ("SmBiosTableDxe", "EFI_BOOT_SERVICE_DRIVER"),
)

O1_PATCH = PATCHES / "0001-o1acpidxe-cfb93724-nondiscoverable-api.patch"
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


def verify_revs() -> None:
    print("=== 1. Offline SHA verification ===")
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


def assemble_overlay(ws: Path, edk2: Path) -> None:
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


def run_preflights(ws: Path, edk2: Path) -> None:
    print("=== 2. UniXNU board guard & firmware preflights ===")
    board = tomllib.loads((UPSTREAM / "board.toml").read_text(encoding="utf-8"))
    if board["board"]["name"] != "jinghu" or board["board"]["example"] is not True:
        raise SystemExit("board.toml example guard must stay True for jinghu")
    print("GUARD board.toml example=true preserved")

    # Confirm formal CLI entry is refused before build
    cli_out = WORK / "cli-out"
    cli_cmd = [
        "python3",
        str(H3_REPOS / "UniXNU/unixnu"),
        "build",
        "firmware",
        "-D",
        str(UPSTREAM),
        "--out",
        str(cli_out),
        "--local-module",
        f"soc:xring-o1={H3_REPOS / 'UniXNU-xring-o1-common'}",
        "--uefi",
        str(ws),
        "--edk2",
        str(edk2),
        "--clang-bin",
        str(CLANG_BIN_DIR),
    ]
    res = subprocess.run(cli_cmd, text=True, capture_output=True)
    combined = (res.stdout + res.stderr).strip()
    if res.returncode != 1 or "EXAMPLE device repository" not in combined:
        raise SystemExit(f"Expected example refusal (rc=1), got rc={res.returncode}: {combined}")
    print(f"CLI build firmware rc={res.returncode}: {combined.splitlines()[-1]}")

    sys.path.insert(0, str(H3_REPOS / "UniXNU/scripts"))
    from unixnu import bootimg, cli, firmware
    from unixnu.util import Error

    def make_ctx(uefi_path: Path):
        args = cli.parser().parse_args([
            "build",
            "firmware",
            "-D",
            str(UPSTREAM),
            "--out",
            str(WORK / "preflight-out"),
            "--local-module",
            f"soc:xring-o1={H3_REPOS / 'UniXNU-xring-o1-common'}",
            "--uefi",
            str(uefi_path),
            "--edk2",
            str(edk2),
            "--clang-bin",
            str(CLANG_BIN_DIR),
        ])
        return cli.Context(args)

    # Bare Mu-XringO1 must fail need_uefi
    bare_ctx = make_ctx(H3_REPOS / "Mu-XringO1")
    try:
        cli.need_uefi(bare_ctx)
    except Error as exc:
        if "is not a Mu-Silicium checkout" not in str(exc):
            raise SystemExit(f"Unexpected bare need_uefi error: {exc}")
        print(f"PREFLIGHT bare Mu-XringO1 need_uefi -> ERROR: {exc}")
    else:
        raise SystemExit("Expected bare Mu-XringO1 to fail need_uefi")

    # Overlaid Mu-Silicium + Mu-XringO1 must pass need_uefi & preflight_toolchain, fail uefi_config
    ov_ctx = make_ctx(ws)
    got_uefi = cli.need_uefi(ov_ctx)
    print(f"PREFLIGHT overlaid need_uefi -> OK ({got_uefi})")
    firmware.preflight_toolchain(ov_ctx)
    print(f"PREFLIGHT preflight_toolchain -> OK ({ov_ctx.firmware_clang_bin})")
    try:
        firmware.uefi_config(ov_ctx, ws)
    except Error as exc:
        if "board.toml has no [firmware]" not in str(exc):
            raise SystemExit(f"Unexpected uefi_config error: {exc}")
        print(f"PREFLIGHT uefi_config -> ERROR: {exc}")
    else:
        raise SystemExit("Expected uefi_config to fail while [firmware] is absent")
    if (ws / "Resources/Configs/jinghu.toml").exists():
        raise SystemExit("Unexpected Resources/Configs/jinghu.toml in upstream Mu-Silicium")
    print("PREFLIGHT Resources/Configs/jinghu.toml -> ABSENT (expected)")

    print("=== 3. Resources/MuPatches check against mu_basecore cfb93724 ===")
    for name in EXPECTED_MUPATCHES:
        patch_path = ws / "Resources/MuPatches" / name
        subprocess.run(["git", "-C", str(edk2), "apply", "--check", str(patch_path)], check=True)
        print(f"MUPATCH {name} apply --check OK")

    print("=== 4. BootShim ARM64 header check against UniXNU bootimg.compile_shim ===")
    for label, uefi_root in (
        ("Mu-Silicium-2bd31664", REPOS / "Mu-Silicium"),
        ("Mu-XringO1-d2056215", H3_REPOS / "Mu-XringO1"),
    ):
        for req_hdr in (True, False):
            with tempfile.TemporaryDirectory() as td:
                try:
                    shim = bootimg.compile_shim(uefi_root, int(FD_BASE, 16), FD_SIZE_BYTES, req_hdr, Path(td))
                except Error as exc:
                    if not req_hdr:
                        raise SystemExit(f"Unexpected BootShim failure for {label} req_hdr=False: {exc}")
                    print(f"BOOTSHIM {label} req_hdr={req_hdr} -> ERROR: {exc}")
                else:
                    if req_hdr:
                        raise SystemExit(f"Expected BootShim req_hdr=True mismatch for {label}")
                    print(f"BOOTSHIM {label} req_hdr={req_hdr} -> OK ({len(shim)} B)")


def run_edk2_build(ws: Path, edk2: Path, conf: Path, jobs: int, log_path: Path) -> int:
    env = dict(os.environ)
    tools = edk2 / "BaseTools"
    env.update({
        "WORKSPACE": str(ws),
        "EDK_TOOLS_PATH": str(tools),
        "CONF_PATH": str(conf),
        "PACKAGES_PATH": ":".join([
            str(ws),
            str(edk2),
            str(ws / "Silicon/Xring"),
            str(ws / "Silicon/Silicium"),
            str(ws / "Common/Mu"),
            str(ws / "Common/Mu_OEM_Sample"),
            str(ws / "Platforms"),
            str(ws / "Platforms/Xiaomi"),
        ]),
        "PYTHON_COMMAND": "python3",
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
        f"FD_BASE={FD_BASE}",
        "-D",
        f"FD_SIZE={FD_SIZE}",
        "-D",
        f"FD_BLOCKS={FD_BLOCKS}",
    ]
    with log_path.open("w", encoding="utf-8") as logf:
        proc = subprocess.run(cmd, cwd=ws, env=env, stdout=logf, stderr=subprocess.STDOUT)
    return proc.returncode


def run_probe(ws: Path, edk2: Path, jobs: int) -> None:
    logs = WORK / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    conf = WORK / "conf"
    conf.mkdir(parents=True, exist_ok=True)

    print(f"=== 5. Build BaseTools (-j{jobs}) ===")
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
    if not (edk2 / "BaseTools/Source/C/bin/GenFv").is_file():
        raise SystemExit("BaseTools GenFv missing")
    for name in ("target", "tools_def", "build_rule"):
        shutil.copy2(edk2 / "BaseTools/Conf" / f"{name}.template", conf / f"{name}.txt")
    print("BASETOOLS OK")

    for name in EXPECTED_MUPATCHES:
        subprocess.run(["git", "-C", str(edk2), "apply", str(ws / "Resources/MuPatches" / name)], check=True)
    print("MUPATCHES applied to temporary edk2 copy (5/5)")

    print(f"=== 6. Unmodified jinghu.dsc CLANGPDB probe (-n {jobs}, expecting O1AcpiDxe blocker) ===")
    raw_log = logs / "build-unmodified.log"
    rc_raw = run_edk2_build(ws, edk2, conf, jobs, raw_log)
    raw_text = raw_log.read_text(encoding="utf-8", errors="replace")
    if rc_raw != 1:
        raise SystemExit(f"Expected unmodified build rc=1, got rc={rc_raw}")
    required_err_markers = (
        "O1AcpiDxe.c:2304:14: error: incompatible integer to pointer conversion",
        "NonDiscoverableDeviceRegistrationLib.h:51:45",
        "Failed to build module",
        "O1AcpiDxe.inf [AARCH64, CLANGPDB, DEBUG]",
    )
    for marker in required_err_markers:
        if marker not in raw_text:
            raise SystemExit(f"Expected blocker marker missing from raw build log: {marker}")
    print(f"BLOCKER CONFIRMED rc={rc_raw}: O1AcpiDxe.c:2301-2306 RegisterNonDiscoverableMmioDevice() UniqueId API mismatch on mu_basecore cfb93724")

    print(f"=== 7. Single-variable patch probe ({O1_PATCH.name}, -n {jobs}) ===")
    if not O1_PATCH.is_file():
        raise SystemExit(f"Missing patch: {O1_PATCH}")
    subprocess.run(["patch", "-p1", "-d", str(ws)], input=O1_PATCH.read_bytes(), check=True)
    shutil.rmtree(ws / "Build", ignore_errors=True)
    patched_log = logs / "build-patched.log"
    rc_patched = run_edk2_build(ws, edk2, conf, jobs, patched_log)
    if rc_patched != 0:
        tail = "\n".join(patched_log.read_text(encoding="utf-8", errors="replace").splitlines()[-60:])
        raise SystemExit(f"Patched build failed (rc={rc_patched}):\n{tail}")

    out_root = ws / "Build/jinghuPkg/DEBUG_CLANGPDB"
    fd = out_root / "FV/SILICIUM_UEFI.fd"
    if not fd.is_file() or fd.stat().st_size != FD_SIZE_BYTES:
        raise SystemExit(f"Unexpected FD output: {fd}")
    print(f"ARTIFACT SILICIUM_UEFI.fd {fd.stat().st_size} {sha256_file(fd)}")

    xref = (out_root / "FV/Guid.xref").read_text(encoding="utf-8", errors="replace")
    for required_mod in ("Sec", "O1FdtDxe", "O1GopDxe", "O1PmicKeyDxe", "O1UfsDxe", "O1AcpiDxe", "O1AndroidBoot", "O1LinuxBoot", "SmBiosTableDxe", "BdsDxe"):
        if f" {required_mod}\n" not in xref:
            raise SystemExit(f"Missing module in FV Guid.xref: {required_mod}")
    for absent_mod in ("UniXNU", "UniXNUDxe", "UniXNURamDiskDxe", "DarwinBoot"):
        if f" {absent_mod}\n" in xref:
            raise SystemExit(f"Unexpected UniXNU/DarwinBoot module in stock Mu-XringO1 FV: {absent_mod}")
    print("FV_SCOPE stock Mu-XringO1 FVMAIN verified (O1Pkg present; UniXNUPkg/DarwinBootPkg not yet integrated)")

    for name, subsystem in VERIFY_MODULES:
        efi = out_root / "AARCH64" / f"{name}.efi"
        report = subprocess.check_output([str(CLANG_BIN_DIR / "llvm-readobj"), "--file-headers", str(efi)], text=True)
        for marker in (
            "IMAGE_FILE_MACHINE_ARM64 (0xAA64)",
            "Magic: 0x20B",
            f"IMAGE_SUBSYSTEM_{subsystem} ",
            "ImportTableSize: 0x0\n",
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
    if len(sys.argv) != 2 or sys.argv[1] not in ("preflight", "probe"):
        raise SystemExit("usage: verify_fw1.py preflight|probe")
    mode = sys.argv[1]
    jobs = int(os.environ.get("JOBS", "2"))
    verify_revs()
    ws = WORK / "uefi"
    edk2 = WORK / "edk2"
    assemble_overlay(ws, edk2)
    run_preflights(ws, edk2)
    if mode == "probe":
        run_probe(ws, edk2, jobs)


if __name__ == "__main__":
    main()
