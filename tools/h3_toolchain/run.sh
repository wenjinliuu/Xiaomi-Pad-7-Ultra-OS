#!/bin/bash
# Run from the project checkout. See docs/host.md for the two private directories.
set -euo pipefail
umask 077
test "$(id -u)" != 0
here=$(cd "$(dirname "$0")" && pwd)
patches=$(cd "$here/../../patches" && pwd)
old=$(realpath -e "${H3_BASE:?set H3_BASE to the previous H3 lab}")
lab=$(realpath -e "${H3_LAB:?set H3_LAB to a new private directory}")
test "$old" != "$lab"
core="$old/jinghu-work/repos/UniXNU"
cd "$lab"
mkdir -p home sources work out logs
export HOME="$lab/home" GIT_OPTIONAL_LOCKS=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
check_source() {
  test "$(git -C "$1" rev-parse HEAD)" = "$2" || { echo "Unexpected revision in $1" >&2; exit 1; }
  test -z "$(git -C "$1" status --porcelain --untracked-files=no)" || { echo "Dirty input $1" >&2; exit 1; }
}
check_source "$core" ef97191f9624513d043f72de91f778d8e3f4f3d3
check_source "$old/jinghu-work/repos/xnu" ac9718fb1af618d5ce8678d0dc6e8a58f252216f
while read -r name repo sha paths; do
  src="sources/$name"
  if [[ $1 == fetch && ! -e "$src/.git/HEAD" ]]; then
    git init -q "$src"
    git -C "$src" remote add origin "https://github.com/$repo.git"
  fi
  if [[ $1 == fetch ]] && ! git -C "$src" rev-parse --verify -q HEAD >/dev/null; then
    opts=()
    if [[ -n $paths ]]; then
      read -ra dirs <<<"$paths"
      git -C "$src" sparse-checkout set --cone "${dirs[@]}"
      opts+=(--filter=blob:none)
    fi
    git -C "$src" fetch -q --depth=1 "${opts[@]}" origin "$sha"
    git -C "$src" checkout -q --detach "$sha"
  fi
  check_source "$src" "$sha"
done < "$here/sources.lock"

case "$1" in
  fetch) exit 0 ;;
  llvm) set -- bash /recipe/llvm.sh ;;
  tools) set -- python3 /recipe/components.py ;;
  check) set -- python3 /recipe/check.py ;;
  prep|kernel|kernel-stage)
    check_source "$old/upstream" 8fd49e15ecb4f781c9b8ce299a19310d1e54d314
    if [[ $1 == prep ]]; then
      set -- python3 /recipe/xnu_prep.py
    else
      check_source "$core/drivers/ArmDTPlatform" 8491e9868afb0571385a875a9c1a4cb3f0dadd18
      for name in UniXNU-xring-o1-common AvailabilityVersions libdispatch libplatform corecrypto-2023 libpthread; do
        pin=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]]["commit"])' \
          "$old/upstream/sources.json" "$name")
        check_source "$old/jinghu-work/repos/$name" "$pin"
      done
      set -- python3 -u /recipe/xnu_kernel.py "$1"
    fi
    ;;
  *) echo "usage: $0 fetch|llvm|tools|check|prep|kernel-stage|kernel" >&2; exit 2 ;;
esac

# Recreate /usr/bin inside the mount namespace without changing the host.
if [[ ! -d bin ]]; then
  python3 - <<'PY'
from pathlib import Path
directory = Path("bin")
directory.mkdir()
shims = {"xcrun", "plutil", "codesign"}
for item in Path("/usr/bin").iterdir():
    if item.name not in shims | {"which", "csh"}:
        (directory/item.name).symlink_to("/base/bin/" + item.name)
(directory/"which").symlink_to("/usr/bin/which.debianutils")
for name in shims:
    (directory/name).symlink_to("/core/scripts/linux/" + name)
(directory/"csh").symlink_to("/host/bin/tcsh")
PY
elif [[ ! -L bin/csh ]]; then
  ln -s /host/bin/tcsh bin/csh
fi
exec env -i PATH=/usr/bin:/bin nice -n 15 ionice -c3 "$old/local/usr/bin/bwrap" \
  --unshare-all --die-with-parent --new-session --ro-bind /usr /usr \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --dev /dev --proc /proc --tmpfs /tmp --dir /tmp/home \
  --ro-bind "$old/host" /host --ro-bind "$old/local/usr" /tools --ro-bind "$core" /core \
  --ro-bind "$old/jinghu-work/repos/xnu" /xnu --ro-bind "$old/jinghu-work/repos" /repos \
  --ro-bind "$old/upstream" /upstream --ro-bind "$here" /recipe --ro-bind "$patches" /patches \
  --ro-bind "$lab/sources" /sources --bind "$lab/work" /work --bind "$lab/out" /opt/unixnu-linux \
  --ro-bind "$lab/bin" /usr/bin --ro-bind /usr/bin /base/bin --symlink /usr/lib /base/lib --symlink /usr/libexec /base/libexec --symlink /usr/include /base/include \
  --chdir /work --setenv HOME /tmp/home --setenv PYTHONDONTWRITEBYTECODE 1 \
  --setenv PATH /host/usr/lib/llvm-18/bin:/host/usr/bin:/host/bin:/tools/bin:/usr/bin:/bin \
  --setenv LD_LIBRARY_PATH /host/usr/lib/x86_64-linux-gnu:/tools/lib/x86_64-linux-gnu \
  --setenv BISON_PKGDATADIR /host/usr/share/bison --setenv M4 /host/usr/bin/m4 \
  --setenv CPLUS_INCLUDE_PATH /host/usr/include:/host/usr/include/x86_64-linux-gnu \
  --setenv C_INCLUDE_PATH /host/usr/include:/host/usr/include/x86_64-linux-gnu \
  --setenv LIBRARY_PATH /host/usr/lib/x86_64-linux-gnu "$@"
