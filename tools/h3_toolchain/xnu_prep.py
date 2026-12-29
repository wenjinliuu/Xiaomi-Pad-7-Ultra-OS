"""Offline header and support archive regression, including the arm64 control."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

from xnu_stage import require, run_logged, stage_tree

sys.path.insert(0, "/core/scripts")
from unixnu import kernel

PROFILE_SOURCES = (
    "InstrProfiling",
    "InstrProfilingBuffer",
    "InstrProfilingPlatformDarwin",
    "InstrProfilingWriter",
    "InstrProfilingInternal",
    "InstrProfilingVersionVar",
)


stage, root, env, host_wrap = stage_tree("prep-")
linux = kernel.linux_env(SimpleNamespace(tree=root))
env.update(linux)
xnu_work = root / ".cache/xnu-work"
fakeroot = root / ".cache/fakeroot"
r_src = run_logged(stage, "03_prepare_xnu_source",
                   [sys.executable, root / "scripts/prepare-xnu-source.py"], root, env)
require("Restored 5 omitted public headers" in r_src.stdout, r_src.stdout)
r_lin = run_logged(stage, "04_prepare_xnu_linux_source",
                   [sys.executable, root / "scripts/linux/prepare-xnu.py", "source"], root, env)
for marker in ("makesyscalls.sh", "arm64_isa_compatibility.h", "kextsymboltool.c"):
    require(marker in r_lin.stdout, f"missing linux rewrite {marker}")
require((fakeroot / "usr/include/TargetConditionals.h").is_file(), "TargetConditionals.h")

# 4. Stage libplatform headers and unifdef'd libdispatch/os headers.
(fakeroot / "usr/local/include/kernel").mkdir(parents=True, exist_ok=True)
(root / "build/xnu/obj/EXPORT_HDRS/libsa").mkdir(parents=True, exist_ok=True)
shutil.copytree("/repos/libplatform/include", fakeroot / "usr/local/include", dirs_exist_ok=True)
shutil.copytree("/repos/libplatform/private", fakeroot / "usr/local/include", dirs_exist_ok=True)
shutil.copytree("/repos/libplatform/private/platform",
                fakeroot / "System/Library/Frameworks/Kernel.framework/Versions/A/PrivateHeaders/platform",
                dirs_exist_ok=True)
os_hdrs = fakeroot / "usr/local/include/os"
os_hdrs.mkdir(parents=True, exist_ok=True)
for header in Path("/repos/libdispatch/os").glob("*.h"):
    res = subprocess.run(["unifdef", "-DKERNEL=1", "-DOS_FIREHOSE_SPI=1",
                          "-DOS_VOUCHER_ACTIVITY_SPI_TYPES=1",
                          "-UOS_VOUCHER_ACTIVITY_SPI", str(header)], capture_output=True)
    require(res.returncode in (0, 1), res.stderr.decode())
    (os_hdrs / header.name).write_bytes(res.stdout)

clt = Path(linux["CLT_PREFIX"])
hdr_env = dict(
    env,
    XNU_AVAILABILITY_PL=str(fakeroot / "usr/local/libexec/availability.pl"),
    PLATFORM="iPhoneOS",
    HOST_CC=str(host_wrap),
    MIGCOM=str(clt / "libexec/migcom"),
    KERNEL_SDKROOT=str(fakeroot),
)
mem_bytes = str(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"))
ncpu = str(os.cpu_count() or 4)
run_logged(stage, "05_installhdrs", [
    "make", "-C", xnu_work, "installhdrs",
    "SDKROOT=macosx", "ARCH_CONFIGS=ARM64", "MACHINE_CONFIGS=BCM2837", "KERNEL_CONFIGS=DEVELOPMENT",
    "RC_DARWIN_KERNEL_VERSION=25.5.0", "RC_ProjectSourceVersion=12377.121.6", "MAKEJOBS=-j3",
    f"OBJROOT={root / 'build/xnu/obj'}", f"SYMROOT={root / 'build/xnu/sym'}",
    f"DSTROOT={fakeroot}", "TIGHTBEAMC=tightbeamc-not-supported", "BUILD_DSYM=0",
    f"MEMORY_SIZE={mem_bytes}", f"SYSCTL_HW_PHYSICALCPU={ncpu}", f"SYSCTL_HW_LOGICALCPU={ncpu}",
    f"LD_KERNEL_LIBS={fakeroot / 'usr/local/lib/kernel/libcc_kext.a'}",
], root, hdr_env)

kf = fakeroot / "System/Library/Frameworks/Kernel.framework/Versions/A"
hdr_count = sum(1 for _ in (kf / "Headers").rglob("*.h"))
priv_count = sum(1 for _ in (kf / "PrivateHeaders").rglob("*.h"))
require((kf / "Headers/kern/clock.h").is_file() or (kf / "PrivateHeaders/kern/clock.h").is_file(),
        "Kernel.framework kern/clock.h")
print(f"Kernel.framework: Headers={hdr_count}, PrivateHeaders={priv_count}", flush=True)

# 6. Verify arm64e build-firehose.sh passes with patched 4-arg __ptrauth Clang.
run_logged(
    stage, "06_firehose_arm64e",
    ["bash", root / "scripts/build-firehose.sh"],
    root, dict(hdr_env, UNIXNU_XNU_ARCH="arm64e", UNIXNU_IOS_VERSION="27.0"),
    expect_rc=0,
)
fh_arm64e = stage / "libfirehose_kernel_arm64e.a"
shutil.copyfile(fakeroot / "usr/local/lib/kernel/libfirehose_kernel.a", fh_arm64e)

# Keep arm64 control verification as well.
run_logged(
    stage, "07_firehose_arm64_control",
    ["bash", root / "scripts/build-firehose.sh"],
    root, dict(hdr_env, UNIXNU_XNU_ARCH="arm64", UNIXNU_IOS_VERSION="27.0"),
    expect_rc=0,
)

# 7. Build libcc_kext.a via prepare-xnu.py libs (arm64) and verify all 6 profile units on arm64e.
llvm_src = (root / ".cache/linux/llvm-project").resolve()
run_logged(stage, "08_prepare_xnu_libs_arm64",
           [sys.executable, root / "scripts/linux/prepare-xnu.py", "libs"], root, hdr_env)

arm64e_dir = stage / "cc_kext_arm64e"
arm64e_dir.mkdir()
rt = llvm_src / "compiler-rt"
objs = []
for name in PROFILE_SOURCES:
    obj = arm64e_dir / f"{name}.o"
    run_logged(stage, f"09_cc_kext_arm64e_{name}", [
        "xcrun", "clang", "-target", "arm64e-apple-ios27.0", "-arch", "arm64e",
        "-isysroot", fakeroot, "-mkernel", "-DKERNEL_USE", "-O3", "-fPIC", "-w",
        "-I", rt / "include", "-I", kf / "Headers",
        "-idirafter", "/sources/Libc/include", "-idirafter", xnu_work / "libsyscall/wrappers",
        "-c", rt / f"lib/profile/{name}.c", "-o", obj,
    ], root, hdr_env)
    objs.append(obj)
cc_arm64e = arm64e_dir / "libcc_kext_arm64e.a"
run_logged(stage, "09_cc_kext_arm64e_libtool",
           ["xcrun", "libtool", "-static", "-o", cc_arm64e, *objs], root, hdr_env)

for label, path, expect_arch in (
    ("libfirehose_kernel.a (arm64e)", fh_arm64e, "arm64e"),
    ("libfirehose_kernel.a (arm64 control)", fakeroot / "usr/local/lib/kernel/libfirehose_kernel.a", "arm64"),
    ("libcc_kext.a (prepare-xnu.py arm64)", fakeroot / "usr/local/lib/kernel/libcc_kext.a", "arm64"),
    ("libcc_kext_arm64e.a (6-unit probe)", cc_arm64e, "arm64e"),
):
    lipo = subprocess.check_output(["xcrun", "lipo", "-info", str(path)], env=hdr_env, text=True).strip()
    require(lipo.endswith(f"architecture: {expect_arch}"), lipo)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    print(f"ARTIFACT {label}: {path.stat().st_size} bytes, {expect_arch}, sha256={digest}", flush=True)

print("XNU Linux prep checks complete. Kernel not linked; example guard preserved.")
