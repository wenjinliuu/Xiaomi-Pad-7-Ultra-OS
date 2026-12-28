"""Feed public header blobs from the locked Git trees to UniXNU's offline cache."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

profile = Path("/core/profiles/os/macos-27.3-26C5035r/profile.toml")
os_config = tomllib.loads(profile.read_text())["os"]
driver = os_config["driverkit_tag"].removeprefix("xnu-")
trust = os_config["trustcache_tag"].removeprefix("xnu-")
os.environ.update(UNIXNU_DRIVERKIT_TAG="xnu-" + driver, UNIXNU_TRUSTCACHE_TAG="xnu-" + trust)
cache = Path(".cache/sources")
cache.mkdir(parents=True, exist_ok=True)
tree = Path(".cache/xnu-work")
(tree / "iokit/DriverKit").mkdir(parents=True, exist_ok=True)

expected = []
for repo, directory, key in [
    ("/xnu", "iokit/DriverKit", f"driverkit-{driver}"),
    ("/xnu", "iokit/DriverKit/crypto", f"driverkit-crypto-{driver}"),
    ("/sources/trust-xnu", "EXTERNAL_HEADERS/TrustCache", f"trustcache-{trust}"),
]:
    entries = []
    listing = subprocess.check_output(["git", "-C", repo, "ls-tree", f"HEAD:{directory}"], text=True)
    for line in listing.splitlines():
        info, name = line.split("\t", 1)
        if not name.endswith(".h"):
            continue
        path = Path(repo, directory, name)
        entries.append(dict(type="file", name=name, sha=info.split()[2], download_url=path.as_uri()))
        expected.append((path, tree / directory / name))
    if not entries:
        raise SystemExit(f"No headers for {key}")
    print(directory, len(entries), flush=True)
    (cache / f"xnu-{key}.json").write_text(json.dumps(entries))

subprocess.run([sys.executable, "/core/scripts/prepare-xnu-source.py"], check=True)
for source, copy in expected:
    if source.read_bytes() != copy.read_bytes():
        raise SystemExit(f"Header mismatch: {copy}")
print("Verified public headers:", len(expected))
