"""Build the non-LLVM tools using the pinned UniXNU recipes in the offline sandbox."""
from pathlib import Path
import runpy
import shutil
import subprocess

work = Path("/work")
prefix = Path("/opt/unixnu-linux")
clt = prefix / "CommandLineTools/usr"
xct = prefix / "XcodeDefault.xctoolchain/usr"
include = clt.parent / "SDKs/MacOSX.sdk/usr/include"
linux = Path("/core/scripts/linux")
setup = runpy.run_path(str(linux / "setup-toolchain.py"))


def local_checkout(directory, url, ref):
    # run.sh already checked the resolved commits, including the three named refs.
    src = Path("/sources") / directory.name
    if not directory.exists():
        subprocess.run(["git", "clone", "-q", "--shared", src, directory], check=True)
    heads = [subprocess.check_output(["git", "-C", d, "rev-parse", "HEAD"])
             for d in (src, directory)]
    if heads[0] != heads[1]:
        raise SystemExit(f"Wrong revision in {directory}")


# Replace network acquisition only. Never call main(), which installs system packages.
setup["cctools"].__globals__["git_checkout"] = local_checkout
host = setup["host_tools"]()
setup["cctools"](clt, include, work, 2, host)
setup["mig"](clt, include, work, host)
setup["host_cc"](clt, include, host)
if not (xct / "bin/iig").exists():
    setup["iig"](xct, work, host)
setup["lzfse"](prefix, work)
for name in setup["CLT_SHIMS"]:
    target = clt / "bin" / name
    shutil.copy2(linux / name, target)
    target.chmod(0o755)
for name in setup["USR_BIN_SHIMS"]:
    if not (Path("/usr/bin") / name).samefile(linux / name):
        raise SystemExit(f"Missing sandbox shim {name}")
