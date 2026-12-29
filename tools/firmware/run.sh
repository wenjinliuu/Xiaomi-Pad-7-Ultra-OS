#!/bin/bash
# Isolated offline/online runner for jinghu firmware track (FW1-FW3).
# Keeps H3_BASE strictly read-only, isolates all new fetches & builds in FW_LAB,
# and defaults compile concurrency to JOBS=2.
set -euo pipefail
umask 077
test "$(id -u)" != 0

here=$(cd "$(dirname "$0")" && pwd)
repo_root=$(cd "$here/../.." && pwd)
base=$(realpath -e "${H3_BASE:?set H3_BASE to read-only H3 lab (e.g. ~/jinghu-h3.zI19NN0C)}")
lab=$(realpath -e "${FW_LAB:?set FW_LAB to isolated firmware lab (e.g. ~/jinghu-fw.XXXXXXXX)}")
test "$base" != "$lab"
jobs=${JOBS:-2}

mode=${1:-}
case "$mode" in
  fetch|preflight|probe|fw2|fw3) ;;
  *) echo "usage: $0 fetch|preflight|probe|fw2|fw3" >&2; exit 2 ;;
esac

mkdir -p "$lab/repos" "$lab/logs"

if [[ "$mode" == fetch ]]; then
  exec env -i PATH=/usr/bin:/bin timeout 600s nice -n 10 "$base/local/usr/bin/bwrap" \
    --unshare-user --unshare-pid --unshare-ipc --unshare-uts --die-with-parent --new-session \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --dev /dev --proc /proc --tmpfs /tmp --dir /tmp/home \
    --ro-bind /etc/resolv.conf /etc/resolv.conf --ro-bind /etc/ssl/certs /etc/ssl/certs \
    --ro-bind "$here" /recipe \
    --bind "$lab/repos" /repos \
    --chdir /repos \
    --setenv GIT_ALLOW_PROTOCOL https --setenv HOME /tmp/home --setenv GIT_TERMINAL_PROMPT 0 \
    --setenv PATH /usr/bin:/bin \
    -- bash -euo pipefail -c '
      while read -r name repo sha paths; do
        [[ -z "$name" || "$name" == \#* ]] && continue
        if [[ ! -d "$name/.git" ]]; then
          git init -q "$name"
          git -C "$name" remote add origin "https://github.com/$repo.git"
          git -C "$name" config extensions.partialClone origin
          git -C "$name" config remote.origin.promisor true
          git -C "$name" config remote.origin.partialCloneFilter blob:none
        fi
        read -ra dirs <<<"$paths"
        git -C "$name" sparse-checkout set --cone "${dirs[@]}"
        if [[ "$(git -C "$name" rev-parse --verify -q HEAD || true)" != "$sha" ]]; then
          git -C "$name" fetch -q --depth=1 --filter=blob:none origin "$sha"
          git -C "$name" checkout -q --detach "$sha"
        fi
        test "$(git -C "$name" rev-parse HEAD)" = "$sha"
        echo "FETCH_OK $name $sha"
      done < /recipe/sources.lock

      mapfile -t subs < <(awk "NF==2 && \$1 !~ /^#/ {print \$1}" /recipe/submodules.lock)
      git -C mu_basecore submodule update --init --checkout --depth=1 -- "${subs[@]}"
      while read -r sub sha; do
        [[ -z "$sub" || "$sub" == \#* ]] && continue
        test "$(git -C "mu_basecore/$sub" rev-parse HEAD)" = "$sha"
        echo "SUBMODULE_OK $sub $sha"
      done < /recipe/submodules.lock
    '
fi

# Clean per-run writable workspace for offline preflight / probe / fw2
rm -rf "$lab/work"
mkdir -p "$lab/work"

if [[ "$mode" == fw3 ]]; then
  script=/recipe/verify_fw3.py
  script_args=()
elif [[ "$mode" == fw2 ]]; then
  script=/recipe/verify_fw2.py
  script_args=()
else
  script=/recipe/verify_fw1.py
  script_args=("$mode")
fi

exec env -i PATH=/usr/bin:/bin timeout 900s nice -n 10 ionice -c3 "$base/local/usr/bin/bwrap" \
  --unshare-all --die-with-parent --new-session \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --dev /dev --proc /proc --tmpfs /tmp --dir /tmp/home \
  --ro-bind "$base/local/usr" /tools \
  --ro-bind "$base/host" /host \
  --ro-bind "$base/upstream" /upstream \
  --ro-bind "$base/jinghu-work/repos" /h3-repos \
  --ro-bind "$lab/repos" /fw-repos \
  --ro-bind "$here" /recipe \
  --ro-bind "$repo_root/patches/firmware" /fw-patches \
  --ro-bind "$repo_root/patches/unixnu" /unixnu-patches \
  --bind "$lab/work" /work \
  --chdir /work \
  --setenv HOME /tmp/home --setenv PYTHONDONTWRITEBYTECODE 1 --setenv PYTHONHASHSEED 0 --setenv JOBS "$jobs" \
  --setenv PATH /host/usr/lib/llvm-18/bin:/host/usr/bin:/host/bin:/tools/bin:/usr/bin:/bin \
  --setenv LD_LIBRARY_PATH /host/usr/lib/x86_64-linux-gnu:/tools/lib/x86_64-linux-gnu \
  -- python3 -X utf8 "$script" "${script_args[@]}"
