"""Offline jinghu kernel experiment. No board build, prelink, or device operations."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from types import SimpleNamespace

from xnu_stage import require, stage_tree

SOC = Path("/repos/UniXNU-xring-o1-common")
OBJ = "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837"
ARCHIVES = [
    ("build-corecrypto-14.py", "corecrypto-2023/libcorecrypto_kernel_noasm.a"),
    ("build-corecrypto-14.py --namespace", "corecrypto-2023/libcorecrypto_kernel_noasm-namespaced.a"),
    ("component:ArmDTPlatform", "armdt-platform/libArmDTPlatform.a"),
    ("component:ArmCpu", "armcpu/libArmCpu.a"),
    ("build-libpthread-kernel.py", "libpthread-kernel/libpthread_kernel.a"),
]


def configure(stage, root, env, host_wrap):
    # The firmware track also maintains UniXNU patches in this directory.
    for name in ("01-linux-target.patch", "02-cc-kext.patch", "03-host-cc.patch", "04-archive-jobs.patch"):
        patch = Path("/patches/unixnu") / name
        print("Applying", patch.name)
        subprocess.run(["git", "apply", patch], cwd=root, check=True)
    for name in ("profiles", "components.toml", "feeds.toml", "patches/libpthread"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).symlink_to(Path("/core") / name)
    for name in ("xnu", "libpthread", "corecrypto-2023"):
        (root / "refer" / name).symlink_to(Path("/repos") / name)
    (root / "drivers").mkdir()
    shutil.copytree(SOC / "drivers/ArmCpu", root / "drivers/ArmCpu")
    subprocess.run(["git", "apply", "/patches/xring-o1/01-optional-sleep.patch"], cwd=root, check=True)
    (root / "drivers/ArmDTPlatform").symlink_to("/core/drivers/ArmDTPlatform")

    sys.path.insert(0, str(root / "scripts"))
    from unixnu import cli, feeds, kernel

    args = cli.parser().parse_args([
        "defconfig", "jinghu_macos_defconfig", "-D", "/upstream", "--out", str(stage / "config"),
        "--local-module", f"soc:xring-o1={SOC}", "-j3",
    ])
    ctx = cli.Context(args)
    require(ctx.example and ctx.name == "jinghu", "jinghu example")
    cli.cmd_defconfig(ctx)
    ctx.tree = root
    sources, _ = feeds.read_sources(ctx)
    modules = {key: SimpleNamespace(source=entry) for key, entry in sources.items() if key[0] == "refer"}
    legacy = kernel.linux_env(SimpleNamespace(tree=root))
    require(legacy["DARWIN_TRIPLE"] == "arm64-apple-ios17.0" and
            "ptrauth" not in legacy["CROSS_EXTRA_FLAGS"], "legacy target")
    env.update(kernel.linux_env(ctx))
    env.update(kernel.xnu_env(ctx))
    env.update(kernel.version_env(modules, ctx))
    env.update(JOBS=str(ctx.jobs), HOST_CC=str(host_wrap), UNIXNU_DEVICE=str(ctx.device),
               UNIXNU_PATCH_LIST=str(stage / "xnu-patches.list"), GIT_OPTIONAL_LOCKS="0")
    require(ctx.board["kernel"]["archives"] == [name for name, _ in ARCHIVES], "archive order")
    require(env["UNIXNU_XNU_ARCH"] == "arm64e" and env["DARWIN_TRIPLE"] == "arm64e-apple-ios27.0"
            and env["UNIXNU_IOS_VERSION"] == env["UNIXNU_SDK_VERSION"] == "27.0"
            and "-fptrauth-function-pointer-type-discrimination" in env["CROSS_EXTRA_FLAGS"]
            and env["UNIXNU_XNU_TARGET"] == "macosx" and env["XNU_ARM64_16K_PAGES"] == "1"
            and env["XNU_NATIVE_ARCH_TIMER"] == env["XNU_NATIVE_PAN"] == "1", "kernel profile")
    print("Kernel target:", env["DARWIN_TRIPLE"], env["UNIXNU_XNU_TARGET"], env["CROSS_EXTRA_FLAGS"])
    print("Example guard:", ctx.example, "jobs:", ctx.jobs)


def run(stage, root, env, name, cmd, bootstrap=False):
    log = stage / f"{name}.log"
    print(f"+ [{name}]", *cmd, "->", log)
    with log.open("w") as stream:
        rc = subprocess.call(cmd, cwd=root, env=env, stdout=stream, stderr=subprocess.STDOUT)
    print(f"rc({name})={rc}")
    if rc:
        # Full Clang diagnostics can exceed 100 MiB. Keep the raw log on disk.
        tail = subprocess.check_output(["tail", "-n", "5000", log], text=True, errors="replace")
        print("\n".join(tail.splitlines()[-24:]))
        missing = set(re.findall(r'^  "([^"]+)", referenced from:', tail, re.M))
        if not (bootstrap and rc == 2 and "Undefined symbols for architecture arm64e" in tail
                and "symbol(s) not found" in tail and missing == {
                    "_native_exit_trace", "_native_gpu_addon_stage",
                    "_native_owner_root_accepted", "_native_owner_root_mount_device",
                }):
            raise SystemExit(rc)
    elif bootstrap:
        raise SystemExit("Unexpected baseline link success: reassess local XNU patches")


def archive(path, env):
    info = subprocess.check_output(["xcrun", "lipo", "-info", path], text=True, env=env)
    require(info.strip().endswith("architecture: arm64e"), info)
    print("ARCHIVE", path.name, path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest())


def audit_objects(obj):
    for name in ("osfmk/DEVELOPMENT/startup.o", "osfmk/DEVELOPMENT/prng_random.o",
                 "iokit/DEVELOPMENT/IOPlatformExpert.cpo"):
        record = json.loads((obj / (name + ".json")).read_text().strip().rstrip(","))
        args = record["arguments"]
        defines = {value for flag, value in zip(args, args[1:]) if flag == "-D"}
        require({"XNU_TARGET_OS_OSX", "XNU_ARM64_16K_PAGES=1", "XNU_NATIVE_PAN=1"} <= defines
                and "-fptrauth-function-pointer-type-discrimination" in args
                and "--target=arm64e-apple-ios27.0" in args
                and not any("/host/usr/include" in arg for arg in args), name)
    files = (obj / "link.filelist").read_text().splitlines()
    require(files, "empty link.filelist")
    for file in files:
        with Path(file).open("rb") as stream:
            magic, cpu, sub, kind = struct.unpack("<4I", stream.read(16))
        require((magic, cpu, sub & 255, kind) == (0xfeedfacf, 0x100000c, 2, 1), file)
    print("Verified arm64e link.filelist objects:", len(files))


def audit_image(image, link_map):
    data = image.read_bytes()
    magic, cpu, sub, kind = struct.unpack_from("<4I", data)
    require((magic, cpu, sub & 255, kind) == (0xfeedfacf, 0x100000c, 2, 2), "arm64e MH_EXECUTE")
    require(struct.unpack_from("<I", data, 24)[0] & 1, "MH_NOUNDEFS")
    require(not subprocess.check_output(["llvm-nm", "-u", image]).strip(), "undefined symbols")
    headers = subprocess.check_output(["llvm-objdump", "--macho", "--private-headers", image], text=True)
    pc = re.search(r"\bpc (0x[0-9a-fA-F]+)", headers)
    symbols = subprocess.check_output(["llvm-nm", image], text=True)
    entry = re.search(r"^([0-9a-fA-F]+) [SsTt] __start$", symbols, re.M)
    require("LC_UNIXTHREAD" in headers and pc and entry and
            int(pc[1], 16) == int(entry[1], 16) != 0, "kernel entry vs __start")
    # llvm-nm reports S for __TEXT_EXEC,__text. Verify the actual mapped section.
    mapping = link_map.read_text(errors="surrogateescape")  # Literal bytes in ld64 symbol names.
    section = re.search(r"^(0x\w+)\s+(0x\w+)\s+__TEXT_EXEC\s+__text$", mapping, re.M)
    require(section and int(section[1], 16) <= int(pc[1], 16) < int(section[1], 16) + int(section[2], 16),
            "entry outside __TEXT_EXEC,__text")
    for _, archive_name in ARCHIVES[2:]:
        require(f"/{archive_name}(" in mapping, f"missing archive members: {archive_name}")
    require("__thread_starts" in headers, "arm64e threaded starts")
    print("KERNEL", image.name, len(data), "pc", pc[1], "sha256", hashlib.sha256(data).hexdigest())


def main():
    stage, root, env, host_wrap = stage_tree("kernel-")
    configure(stage, root, env, host_wrap)
    if sys.argv[1] == "kernel-stage":
        return
    base = ["bash", "scripts/build-xnu-4k-baseline.sh"]
    bootstrap_env = dict(env, XNU_BOOTSTRAP="1", XNU_BOOT_PROGRESS="0")
    run(stage, root, bootstrap_env, "bootstrap", base, bootstrap=True)
    obj = root / OBJ
    audit_objects(obj)
    for name in ("libcc_kext.a", "libfirehose_kernel.a"):
        archive(root / ".cache/fakeroot/usr/local/lib/kernel" / name, env)
    # Keep the baseline bootstrap and its 176-patch hash independent of the local fixes.
    work = root / ".cache/xnu-work"
    for patch in sorted(Path("/patches/xnu").glob("*.patch")):
        print("Applying", patch.name)
        subprocess.run(["git", "apply", patch], cwd=work, check=True)
    run(stage, root, bootstrap_env, "bootstrap-fixed", base)
    image = obj / "mach.development.bcm2837.unstripped"
    bootstrap_hash = hashlib.sha256(image.read_bytes()).hexdigest()
    print("BOOTSTRAP", image.stat().st_size, "sha256", bootstrap_hash)
    for index, (entry, output) in enumerate(ARCHIVES, 1):
        if entry.startswith("component:"):
            args = ["build-arm-driver.py", entry.split(":")[1]]
        else:
            args = entry.split()
        run(stage, root, env, f"archive-{index}", ["python3", "scripts/" + args[0], *args[1:]])
        archive(root / "build" / output, env)
    link_map = stage / "link.map"
    final_env = dict(env, XNU_BOOTSTRAP="0", XNU_EXTRA_LD_ARCHIVES=f"-Wl,-map,{link_map}")
    run(stage, root, final_env, "link", base)
    audit_objects(obj)
    require(hashlib.sha256(image.read_bytes()).hexdigest() != bootstrap_hash, "stale bootstrap kernel")
    audit_image(image, link_map)


if __name__ == "__main__":
    main()
