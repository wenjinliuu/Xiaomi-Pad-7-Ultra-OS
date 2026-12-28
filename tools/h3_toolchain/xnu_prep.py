"""Offline XNU 12377.121.6 Linux preparation check (example guard stays enabled)."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace

sys.path.insert(0, "/core/scripts")
sys.path.insert(0, "/upstream")
from tools import stage_os
from unixnu import kernel

EXPECTED_TREE = "92d3fe2fd2d37f5e404d34058d090300fcba8cfd"
EXPECTED_PTRAUTH_ERR = "'__ptrauth' qualifier must take between 1 and 3 arguments"
PROFILE_SOURCES = (
    "InstrProfiling",
    "InstrProfilingBuffer",
    "InstrProfilingPlatformDarwin",
    "InstrProfilingWriter",
    "InstrProfilingInternal",
    "InstrProfilingVersionVar",
)


def require(condition, label):
    if not condition:
        raise SystemExit(f"Failed: {label}")


def run_logged(stage, name, cmd, cwd, env, expect_rc=0):
    print(f"+ [{name}]", *map(str, cmd), flush=True)
    result = subprocess.run(
        list(map(str, cmd)),
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    (stage / f"{name}.log").write_text(result.stdout)
    print(f"rc({name})={result.returncode}", flush=True)
    if expect_rc is not None and result.returncode != expect_rc:
        tail = "\n".join(result.stdout.splitlines()[-30:])
        raise SystemExit(f"{name} exited {result.returncode} (expected {expect_rc}):\n{tail}")
    return result


def resolve_series(series_file, soc_dir):
    out = []
    for line in series_file.read_text().splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        if entry.startswith("soc:"):
            path = soc_dir / entry.split(":", 1)[1]
        elif entry.startswith("arch:"):
            path = Path("/core/profiles/arch/arm64e") / entry.split(":", 1)[1]
        elif entry.startswith("os:"):
            path = Path("/core/profiles/os/macos-27.3-26C5035r") / entry.split(":", 1)[1]
        elif entry.startswith("device:"):
            path = Path("/upstream") / entry.split(":", 1)[1]
        else:
            path = series_file.parent / entry
        out.append(path.resolve())
    return out


board = tomllib.loads(Path("/upstream/board.toml").read_text())
require(board["board"]["name"] == "jinghu" and board["board"]["example"] is True,
        "example guard must remain enabled")

stage = Path(tempfile.mkdtemp(prefix="prep-", dir="/work"))
root = stage / "tree"
root.mkdir()
print("Results:", stage, flush=True)
shutil.copytree("/core/scripts", root / "scripts", dirs_exist_ok=True)
(root / "refer").mkdir()
for name in ("libplatform", "libdispatch", "AvailabilityVersions"):
    os.symlink(f"/repos/{name}", root / "refer" / name)

# 1. Resolve and apply the 176 pinned jinghu patches; verify exact H1 tree hash.
stage_os.stage(Path("/core"), stage / "os")
soc_dir = Path("/repos/UniXNU-xring-o1-common")
patch_list = (
    resolve_series(Path("/core/profiles/arch/arm64e/patches/xnu/series"), soc_dir)
    + resolve_series(Path("/upstream/patches/xnu/series"), soc_dir)
    + resolve_series(stage / "os/series", soc_dir)
)
require(len(patch_list) == 176, f"patch count {len(patch_list)}")

linux = kernel.linux_env(SimpleNamespace(tree=root))
env = dict(os.environ, **linux, ZERO_AR_DATE="1")
for key in ("C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "LIBRARY_PATH"):
    env.pop(key, None)

xnu_work = root / ".cache/xnu-work"
run_logged(stage, "01_clone_xnu", ["git", "clone", "-q", "--shared", "/xnu", xnu_work], root, env)
for idx, patch in enumerate(patch_list, 1):
    res = subprocess.run(["git", "-C", str(xnu_work), "apply", "--whitespace=nowarn", str(patch)],
                         capture_output=True, text=True)
    require(res.returncode == 0, f"patch {idx} {patch.name}: {res.stderr}")
subprocess.run(["git", "-C", str(xnu_work), "add", "-A"], check=True)
tree_hash = subprocess.check_output(["git", "-C", str(xnu_work), "write-tree"], text=True).strip()
require(tree_hash == EXPECTED_TREE, f"patched tree {tree_hash}")
print("Patched XNU tree:", tree_hash, flush=True)

# 2. Install AvailabilityVersions into the private fakeroot.
fakeroot = root / ".cache/fakeroot"
fakeroot.mkdir(parents=True, exist_ok=True)
av_env = dict(os.environ, PATH=f"{root / 'scripts/linux'}:{os.environ['PATH']}")
run_logged(stage, "02_availability", [
    "make", "-C", "/repos/AvailabilityVersions", "install", "-j4",
    f"OBJROOT={root / 'build/availability'}",
    f"SYMROOT={root / 'build/availability'}",
    f"DSTROOT={fakeroot}",
    f"CMAKE={shutil.which('cmake')}",
    f"NINJA={shutil.which('ninja')}",
], root, av_env)

# 3. Restore omitted public headers offline and run prepare-xnu.py source.
os_cfg = tomllib.loads(Path("/core/profiles/os/macos-27.3-26C5035r/profile.toml").read_text())["os"]
driver_tag, trust_tag = os_cfg["driverkit_tag"], os_cfg["trustcache_tag"]
driver, trust = driver_tag.removeprefix("xnu-"), trust_tag.removeprefix("xnu-")
cache_src = root / ".cache/sources"
cache_src.mkdir(parents=True, exist_ok=True)
for repo, directory, key in (
    ("/xnu", "iokit/DriverKit", f"driverkit-{driver}"),
    ("/xnu", "iokit/DriverKit/crypto", f"driverkit-crypto-{driver}"),
    ("/sources/trust-xnu", "EXTERNAL_HEADERS/TrustCache", f"trustcache-{trust}"),
):
    entries = []
    listing = subprocess.check_output(["git", "-C", repo, "ls-tree", f"HEAD:{directory}"], text=True)
    for line in listing.splitlines():
        info, fname = line.split("\t", 1)
        if fname.endswith(".h"):
            entries.append(dict(type="file", name=fname, sha=info.split()[2],
                                download_url=Path(repo, directory, fname).as_uri()))
    (cache_src / f"xnu-{key}.json").write_text(json.dumps(entries))

env["UNIXNU_DRIVERKIT_TAG"] = driver_tag
env["UNIXNU_TRUSTCACHE_TAG"] = trust_tag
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

# 5. Host-only wrapper so non-root unpacked libbsd/uuid headers stay off target clang.
host_wrap = stage / "host-cc-wrap.sh"
host_wrap.write_text(
    "#!/bin/sh\n"
    "compile_only=0\n"
    'for a in "$@"; do [ "$a" = "-c" ] && compile_only=1; done\n'
    'if [ "$compile_only" = 0 ]; then\n'
    "  exec /opt/unixnu-linux/CommandLineTools/usr/bin/xnu-host-cc \\\n"
    "    -isystem /host/usr/include -isystem /host/usr/include/x86_64-linux-gnu \\\n"
    '    "$@" -L/host/usr/lib/x86_64-linux-gnu\n'
    "else\n"
    "  exec /opt/unixnu-linux/CommandLineTools/usr/bin/xnu-host-cc \\\n"
    "    -isystem /host/usr/include -isystem /host/usr/include/x86_64-linux-gnu \\\n"
    '    "$@"\n'
    "fi\n"
)
host_wrap.chmod(0o755)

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
    "RC_DARWIN_KERNEL_VERSION=25.5.0", "RC_ProjectSourceVersion=12377.121.6", "MAKEJOBS=-j4",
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

# 6. Reproduce the arm64e 4-arg __ptrauth blocker on build-firehose.sh, then confirm arm64 control.
fh_arm64e = run_logged(
    stage, "06_firehose_arm64e",
    ["bash", root / "scripts/build-firehose.sh"],
    root, dict(hdr_env, UNIXNU_XNU_ARCH="arm64e", UNIXNU_IOS_VERSION="27.0"),
    expect_rc=1,
)
require(EXPECTED_PTRAUTH_ERR in fh_arm64e.stdout and "OS_PTRAUTH_SIGNED_PTR_AUTH_NULL" in fh_arm64e.stdout,
        "unexpected arm64e firehose failure; reassess blocker")
print("Confirmed arm64e firehose blocker:", EXPECTED_PTRAUTH_ERR, flush=True)

run_logged(
    stage, "07_firehose_arm64_control",
    ["bash", root / "scripts/build-firehose.sh"],
    root, dict(hdr_env, UNIXNU_XNU_ARCH="arm64", UNIXNU_IOS_VERSION="27.0"),
    expect_rc=0,
)

# 7. Build libcc_kext.a via prepare-xnu.py libs (arm64) and verify all 6 profile units on arm64e.
linux_cache = root / ".cache/linux"
linux_cache.mkdir(parents=True, exist_ok=True)
llvm_src = Path("/sources/llvm-project")
if not (llvm_src / "compiler-rt/lib/profile/InstrProfiling.c").is_file():
    llvm_src = Path("/work/llvm-project")
os.symlink(llvm_src, linux_cache / "llvm-project")
os.symlink("/sources/Libc", linux_cache / "Libc")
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
    ("libfirehose_kernel.a (arm64 control)", fakeroot / "usr/local/lib/kernel/libfirehose_kernel.a", "arm64"),
    ("libcc_kext.a (prepare-xnu.py arm64)", fakeroot / "usr/local/lib/kernel/libcc_kext.a", "arm64"),
    ("libcc_kext_arm64e.a (6-unit probe)", cc_arm64e, "arm64e"),
):
    lipo = subprocess.check_output(["xcrun", "lipo", "-info", str(path)], env=hdr_env, text=True).strip()
    require(lipo.endswith(f"architecture: {expect_arch}"), lipo)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    print(f"ARTIFACT {label}: {path.stat().st_size} bytes, {expect_arch}, sha256={digest}", flush=True)

print("XNU Linux prep checks complete. Kernel not linked; example guard preserved.")
