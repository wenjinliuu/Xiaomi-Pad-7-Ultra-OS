"""Offline XNU 12377.121.6 Linux preparation check (example guard stays enabled)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

sys.path.insert(0, "/upstream")
from tools import stage_os

EXPECTED_TREE = "92d3fe2fd2d37f5e404d34058d090300fcba8cfd"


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


def stage_tree(prefix):
    board = tomllib.loads(Path("/upstream/board.toml").read_text())
    require(board["board"]["name"] == "jinghu" and board["board"]["example"] is True,
            "example guard must remain enabled")

    stage = Path(tempfile.mkdtemp(prefix=prefix, dir="/work"))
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

    (stage / "xnu-patches.list").write_text("".join(f"{patch}\n" for patch in patch_list))
    env = dict(os.environ, ZERO_AR_DATE="1")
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
    # AvailabilityVersions invokes Ninja directly, outside the make jobserver.
    ninja = stage / "ninja"
    ninja.write_text(f'#!/bin/sh\nexec {shutil.which("ninja")} -j3 "$@"\n')
    ninja.chmod(0o755)
    av_env = dict(os.environ, PATH=f"{root / 'scripts/linux'}:{os.environ['PATH']}")
    run_logged(stage, "02_availability", [
        "make", "-C", "/repos/AvailabilityVersions", "install", "-j3",
        f"OBJROOT={root / 'build/availability'}",
        f"SYMROOT={root / 'build/availability'}",
        f"DSTROOT={fakeroot}",
        f"CMAKE={shutil.which('cmake')}",
        f"NINJA={ninja}",
    ], root, av_env)

    # 3. Seed the offline cache for prepare-xnu-source.py.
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
    # Host-only wrapper so non-root unpacked libbsd/uuid headers stay off target clang.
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

    linux_cache = root / ".cache/linux"
    linux_cache.mkdir(parents=True, exist_ok=True)
    llvm_src = Path("/sources/llvm-project")
    if not (llvm_src / "compiler-rt/lib/profile/InstrProfiling.c").is_file():
        llvm_src = Path("/work/llvm-project")
    os.symlink(llvm_src, linux_cache / "llvm-project")
    os.symlink("/sources/Libc", linux_cache / "Libc")
    return stage, root, env, host_wrap
