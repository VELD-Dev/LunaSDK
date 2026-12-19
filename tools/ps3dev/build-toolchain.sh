#!/usr/bin/env bash
# Build the PS3 toolchain LunaSDK is pinned to (docs/toolchain.md) into PS3DEV.
#
# Usage: tools/ps3dev/build-toolchain.sh [--prepare-only] [--no-libraries] PS3DEV [WORKDIR]
#
#   PS3DEV   install prefix (created if missing; must be writable)
#   WORKDIR  where sources are checked out and built (default: PS3DEV/../ps3dev-work)
#
# Run it inside the ps3dev container (tools/ps3dev/Containerfile): the pinned
# GCC and binutils do not build with current host compilers. Takes 30-90 min.
#
# ps3toolchain checks GCC, binutils and newlib against SHA-256, but downloads
# PSL1GHT and ps3libraries from their master branch. This script checks both
# out at the pinned commits and packs them where ps3toolchain looks for its
# downloads, so it builds exactly those. The versions used are written to
# PS3DEV/luna-toolchain.txt.
#
# --prepare-only stops after the checkouts (no compiler is built).
# --no-libraries skips ps3libraries (ps3toolchain step 9: zlib, libpng,
# cairo... ported to the PS3). LunaSDK does not use them, and some of their
# download URLs are dead (libzip 0.9.3 on nih.at, 2026-12-19). The mod dev
# image (tools/devcontainer) builds with it.
set -euo pipefail

# Pins. Change them together with docs/toolchain.md, and refresh the ppu
# fixtures (cmake --build --preset ppu -t update-fixtures).
PS3TOOLCHAIN_URL=https://github.com/ps3dev/ps3toolchain
PS3TOOLCHAIN_REV=e13aa539c07abe86cdbcd095dc1340492dbca213
PSL1GHT_URL=https://github.com/ps3dev/PSL1GHT
PSL1GHT_REV=f649a08fd536a9e27c08c7db2d93a2d7ee4c3bbe
PS3LIBRARIES_URL=https://github.com/ps3dev/ps3libraries
PS3LIBRARIES_REV=df6a3a867f55be032a9df30cbdf23664e197d430

prepare_only=0
no_libraries=0
while [ $# -gt 0 ]; do
    case "$1" in
        --prepare-only) prepare_only=1; shift ;;
        --no-libraries) no_libraries=1; shift ;;
        *) break ;;
    esac
done
if [ $# -lt 1 ] || [ $# -gt 2 ]; then
    sed -n '4,8p' "$0" | sed 's/^# \{0,1\}//' >&2
    exit 2
fi
mkdir -p "$1"
PS3DEV=$(cd "$1" && pwd)
WORK=${2:-$(dirname "$PS3DEV")/ps3dev-work}
mkdir -p "$WORK"
WORK=$(cd "$WORK" && pwd)
[ -w "$PS3DEV" ] || { echo "PS3DEV '$PS3DEV' is not writable" >&2; exit 1; }

# checkout <url> <rev> <dir>: a clone of <url> at exactly <rev>.
checkout() {
    local url=$1 rev=$2 dir=$3
    if [ ! -d "$dir/.git" ]; then
        git clone --quiet --filter=blob:none --no-checkout "$url" "$dir"
    fi
    git -C "$dir" fetch --quiet origin "$rev" 2>/dev/null || git -C "$dir" fetch --quiet origin
    git -C "$dir" checkout --quiet --force "$rev"
    git -C "$dir" clean --quiet -fdx
    [ "$(git -C "$dir" rev-parse HEAD)" = "$rev" ] || { echo "$dir: not at $rev" >&2; exit 1; }
}

# pack <repo dir> <archive name>: put a pinned source tarball in ps3toolchain's
# archives/ and record its checksum in archives.txt, replacing the master URL.
pack() {
    local repo=$1 name=$2 rev url archive sha size
    rev=$(git -C "$repo" rev-parse HEAD)
    url=$(git -C "$repo" remote get-url origin)/tarball/$rev
    archive="$WORK/ps3toolchain/archives/$name"
    git -C "$repo" archive --format=tar --prefix="$(basename "$repo")-$rev/" "$rev" | gzip -n > "$archive"
    sha=$(sha256sum "$archive" | cut -d' ' -f1)
    size=$(stat -c %s "$archive")
    local list="$WORK/ps3toolchain/archives/archives.txt"
    grep -q -- "-> $name\$" "$list" || { echo "$list: no entry for $name" >&2; exit 1; }
    sed -i "s#^.* -> $name\$#$sha $size $url -> $name#" "$list"
    echo "$name: $(basename "$repo") $rev (sha256 $sha)"
}

echo "== Sources in $WORK"
checkout "$PS3TOOLCHAIN_URL" "$PS3TOOLCHAIN_REV" "$WORK/ps3toolchain"
checkout "$PSL1GHT_URL" "$PSL1GHT_REV" "$WORK/PSL1GHT"
checkout "$PS3LIBRARIES_URL" "$PS3LIBRARIES_REV" "$WORK/ps3libraries"
pack "$WORK/PSL1GHT" psl1ght.tar.gz
pack "$WORK/ps3libraries" ps3libraries.tar.gz

if [ "$prepare_only" = 1 ]; then
    echo "== Prepared (--prepare-only): run $WORK/ps3toolchain/toolchain.sh with PS3DEV=$PS3DEV"
    exit 0
fi

echo "== Building into $PS3DEV (30-90 min)"
export PS3DEV
export PSL1GHT=$PS3DEV/psl1ght
export PATH=$PS3DEV/bin:$PS3DEV/ppu/bin:$PS3DEV/spu/bin:$PATH
if [ "$no_libraries" = 1 ]; then
    # Every ps3toolchain step but 009-ps3libraries.sh (numbers from scripts/).
    steps=$(ls "$WORK/ps3toolchain/scripts" | sed -n 's/^\([0-9]*\)-.*/\1/p' | grep -v '^009$' | sed 's/^0*//')
    # shellcheck disable=SC2086
    "$WORK/ps3toolchain/toolchain.sh" $steps
else
    "$WORK/ps3toolchain/toolchain.sh"
fi

{
    echo "# Written by LunaSDK tools/ps3dev/build-toolchain.sh on $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "ps3toolchain $PS3TOOLCHAIN_REV"
    echo "PSL1GHT $PSL1GHT_REV"
    if [ "$no_libraries" = 1 ]; then echo "ps3libraries not built (--no-libraries)"; else echo "ps3libraries $PS3LIBRARIES_REV"; fi
    echo "ppu-gcc $("$PS3DEV/ppu/bin/ppu-gcc" -dumpversion)"
    echo "ppu-ld $("$PS3DEV/ppu/bin/ppu-ld" --version | head -1)"
} > "$PS3DEV/luna-toolchain.txt"
echo "== Done: $PS3DEV/luna-toolchain.txt"
cat "$PS3DEV/luna-toolchain.txt"
