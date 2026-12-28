"""Offline functional checks. Only the x86_64 host utilities are executed."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, "/core/scripts")
from unixnu import kernel


def run(*args, env=None):
    print("+", *args, flush=True)
    return subprocess.check_output(args, env=env, text=True)


def require(condition, label):
    if not condition:
        raise SystemExit(f"Failed: {label}")


def check_iig(iig):
    tests = "/sources/iig-port/tests/run.sh"
    env = dict(os.environ, IIG_TOOL=iig, XNU_SRC="/sources/iig-xnu")
    result = run("sh", tests, env=env)
    require("CHECKED=213 FAIL=0" in result, result)
    print("IIG reference:", result.strip())

    # Same generator, newer DriverKit. Preserve the nonzero exit and exact differences.
    env["XNU_SRC"] = "/xnu"
    test = subprocess.run(["sh", tests], env=env, text=True, stdout=subprocess.PIPE)
    print("IIG project vs reference, rc =", test.returncode, test.stdout, flush=True)
    expected = ["IOUserServer.h", "IOUserServer.iig.cpp", "IOUserServer.edits"]
    require(test.returncode == 1 and "CHECKED=213 FAIL=3" in test.stdout
            and re.findall(r"^DIFF (.*)$", test.stdout, re.M) == expected,
            "reassess DriverKit differences")


def check_host(bindir):
    for name in ("installfile", "setsegname"):
        run(bindir / "xnu-host-cc", f"/xnu/SETUP/{name}/{name}.c", "-o", name)
    run("./installfile", "-m", "0644", "/recipe/traits.c", "input.c")
    require(Path("input.c").read_bytes() == Path("/recipe/traits.c").read_bytes(), "installfile")
    run("lzfse", "-encode", "-i", "input.c", "-o", "data.lzfse")
    run("lzfse", "-decode", "-i", "data.lzfse", "-o", "output.c")
    require(Path("input.c").read_bytes() == Path("output.c").read_bytes(), "lzfse")
    plist = Path("sample.plist")
    plist.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<plist version="1.0"><dict><key>k</key><string>v</string></dict></plist>\n'
    )
    require(": OK" in run("/usr/bin/plutil", "-lint", str(plist)), "plutil lint")
    run("/usr/bin/plutil", "-convert", "binary1", "-o", "sample.bplist", str(plist))
    require(Path("sample.bplist").read_bytes().startswith(b"bplist00"), "plutil binary1")
    run("/usr/bin/codesign", "-s", "-", "sample.bplist")
    run("xcrun", "install", "-c", "-S", "-m", "0644", str(plist), "copied.plist")
    require(Path("copied.plist").read_bytes() == plist.read_bytes(), "bsd install shim")
    require("GNU M4" in run("xcrun", "gm4", "--version"), "gm4 shim")


def check_link(arch, platform, version, env):
    obj, archive, image = (arch + suffix for suffix in (".o", ".a", ".macho"))
    flags = ["-ffreestanding", "-mkernel", "-fno-stack-protector"]
    run("xcrun", "clang++", "-x", "c++", "-std=c++17", *flags, "-fsyntax-only", "input.c", env=env)
    run("xcrun", "clang", "-std=c11", *flags, "-c", "input.c", "-o", obj, env=env)
    run("./setsegname", "-s", "__TEXT", "-n", "__H3TEST", "-o", obj + ".alt", obj)
    require("Segment: __H3TEST " in run("llvm-readobj", "--sections", obj + ".alt"), "setsegname")
    run("xcrun", "libtool", "-static", "-o", archive, obj, env=env)
    run("xcrun", "ld", "-static", "-kernel", "-arch", arch, "-platform_version",
        platform, version, version, "-e", "_start", "-o", image, archive, env=env)

    headers = run("llvm-readobj", "--file-headers", image)
    subtype = "ARM64_ALL" if arch == "arm64" else "ARM64E"
    require("CpuType: Arm64 " in headers and "FileType: Executable " in headers
            and f"CPU_SUBTYPE_{subtype} " in headers, headers)
    require(not run("llvm-nm", "-u", image).strip(), "undefined symbols")
    symbols = run("llvm-nm", image)
    commands = run("llvm-objdump", "--macho", "--private-headers", image)
    entry = re.search(r"^([0-9a-fA-F]+) T _start$", symbols, re.M)
    pc = re.search(r"\bpc (0x[0-9a-fA-F]+)", commands)
    require("LC_UNIXTHREAD" in commands and entry and pc
            and int(entry[1], 16) == int(pc[1], 16) != 0, "thread entry vs _start")
    print(image, pc[1], hashlib.sha256(Path(image).read_bytes()).hexdigest())


out = Path(tempfile.mkdtemp(prefix="probe-", dir="/work"))
print("Results:", out, flush=True)
os.chdir(out)
linux = kernel.linux_env(SimpleNamespace(tree=out))
os.environ.update(linux, ZERO_AR_DATE="1")
bindir = Path(linux["CLT_PREFIX"]) / "bin"
xctbin = Path(linux["XCTOOLCHAIN_PREFIX"]) / "bin"
for name in ("clang", "clang++", "cc", "ld", "libtool", "lipo", "nm", "otool", "mig", "install", "gm4"):
    require(run("xcrun", "-find", name).strip() == str(bindir / name), name)
require(run("xcrun", "-find", "iig").strip() == str(xctbin / "iig"), "iig")
check_host(bindir)
run(sys.executable, "/recipe/headers.py")

# Host include paths must not leak into target translation units.
for key in ("C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "LIBRARY_PATH"):
    os.environ.pop(key, None)
print(run("xcrun", "clang", "--version"))
require(run("xcrun", "mig", "-version").strip() == "bootstrap_cmds-138", "MIG version")
run("xcrun", "mig", "-arch", "arm64", "-I/xnu/osfmk", "-header", "reply.h",
    "-user", "user.c", "-server", "server.c", "/xnu/osfmk/mach/clock_reply.defs")
for file in ("reply.h", "user.c", "server.c"):
    require("clock_alarm_reply" in Path(file).read_text(), file)
check_link("arm64", "ios", "17.0", os.environ)
# Test the separate default of the upstream clang shim as well.
mac = os.environ.copy()
for key in ("DARWIN_TRIPLE", "CROSS_EXTRA_FLAGS"):
    mac.pop(key)
check_link("arm64e", "macos", "26.0", mac)
check_iig(run("xcrun", "-find", "iig").strip())
print("Toolchain probes complete. No board image built.")
