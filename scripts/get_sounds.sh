#!/bin/bash
# Large SFZ instruments, fetched when a session needs them (too big for the setup script).
# Usage: bash scripts/get_sounds.sh piano|orchestra|vsco      Play them with "sfz" layers in render_midi.py.
#   piano      Salamander Grand Piano, 0.7 GB, CC BY 3.0
#   orchestra  Virtual Playing Orchestra, 0.6 GB, free for any music (its sources' licences are in Documentation/license.htm)
#   vsco       VSCO 2 CE, 2.2 GB, CC0; also has harp, organ, marimba, upright piano and muted brass
set -euo pipefail
dir="/opt/sfz/${1:-}"
case "${1:-}" in
  piano) url=https://github.com/sfzinstruments/SalamanderGrandPiano/archive/refs/heads/master.tar.gz ;;
  vsco)  url=https://github.com/sgossner/VSCO-2-CE/archive/refs/heads/SFZ.tar.gz ;;
  orchestra)
    tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    curl -fsSL --retry 3 -o "$tmp/waves.zip" https://virtualplaying.com/go/virtual-playing-orchestra-v3-2-wave-files-archive/
    curl -fsSL --retry 3 -o "$tmp/scripts.zip" https://virtualplaying.com/go/virtual-playing-orchestra-v3-3-standard-scripts/
    sha256sum -c --quiet <<<"ca8f1e0b56eede35314994646e5f1f307ec349616c967fbecf627c43aa646e90  $tmp/waves.zip
f0f2bf0e42d2a39c5f49401addcffa840fd8f5525670f5945bf5093a5442bda5  $tmp/scripts.zip"
    for part in waves scripts; do unzip -q -o "$tmp/$part.zip" -d "$tmp/x"; done
    rm -rf "$dir"; mkdir -p /opt/sfz; mv "$tmp/x/Virtual-Playing-Orchestra3" "$dir" ;;
  *) echo "Usage: bash scripts/get_sounds.sh piano|orchestra|vsco"; exit 1 ;;
esac
if [ -n "${url:-}" ]; then
  mkdir -p "$dir"
  curl -fSL --retry 3 "$url" | tar xz --strip-components=1 -C "$dir"
fi
find "$dir" -name '*.sfz' -printf '%P\n' | sort
