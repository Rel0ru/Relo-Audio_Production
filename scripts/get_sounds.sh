#!/bin/bash
# Large SFZ instruments, fetched when a session needs them (too big for the setup script).
# Usage: bash scripts/get_sounds.sh piano|orchestra|vsco|hiphop|keys|minifreak      Play them with "sfz" layers in render_midi.py.
#   piano      Salamander Grand Piano, 0.7 GB, CC BY 3.0
#   orchestra  Virtual Playing Orchestra, 0.6 GB, free for any music (its sources' licences are in Documentation/license.htm)
#   vsco       VSCO 2 CE, 2.2 GB, CC0; also has harp, organ, marimba, upright piano and muted brass
#   hiphop     MusicRadar trap, 808 and hip-hop packs, 0.4 GB: royalty-free in your music, but don't share the files themselves
#   keys       Rhodes (free in any music) and Wurlitzer, Pianet T and CP80 (Greg Sullivan, CC BY 3.0: credit him), 40 MB
#   minifreak  five pads sampled from an Arturia MiniFreak by SHLD Music, 0.3 GB: royalty-free in your music, but not to be shared as sounds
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
  keys)
    rm -rf "$dir"; mkdir -p "$dir"
    git clone -q --depth 1 https://github.com/sfzinstruments/jlearman.jRhodes3c "$dir/rhodes"
    git clone -q --depth 1 https://github.com/sfzinstruments/GregSullivan.E-Pianos "$dir/epianos"
    rm -rf "$dir"/*/.git ;;
  minifreak)
    tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    curl -fsSL --retry 3 -o "$tmp/a.zip" 'https://www.patreon.com/file?h=85944174&m=215224836'
    curl -fsSL --retry 3 -o "$tmp/b.zip" 'https://www.patreon.com/file?h=85944174&m=215224741'
    sha256sum -c --quiet <<<"ab1c37aaa021f95c8d64a7959a51346af0fb496da2a6c0d29d6c2c007f4bbeab  $tmp/a.zip
1d44cd2f5314ce9c2f52bba3cfd8da97e36d901d4b6b7a45300bbca0d9784b13  $tmp/b.zip"
    rm -rf "$dir"; mkdir -p "$dir"
    for part in a b; do unzip -q -o "$tmp/$part.zip" -d "$dir"; done
    rm -f "$dir"/Presets/MNF-005*  # its samples are in another pack
    for f in "$dir"/Presets/MNF-*.sfz; do mv "$f" "$dir/Presets/${f##*/MNF-0??-}"; done ;;
  hiphop)
    tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    base=https://cdn.mos.musicradar.com/audio/samples
    curl -fsSL --retry 3 --parallel -o "$tmp/trap.zip" $base/musicradar-trap-samples.zip \
      -o "$tmp/weight808.zip" $base/musicradar-808-weight-samples.zip -o "$tmp/essentials.zip" $base/sampleradar-hip-hop-essentials-samples.zip
    sha256sum -c --quiet <<<"307b15c58dc174702412ea8197a112ba24682eda75995e29a596bd7dfe6ecb4e  $tmp/trap.zip
32f9cad70ace6982c0c67b8cf3bb9a271b24454013c9d71f2a92914a9e02c975  $tmp/weight808.zip
2633ab9fa6cb21fb5a92e778bcea8a0dd89405e516da4919d1a92c3a1c8b3ea8  $tmp/essentials.zip"
    rm -rf "$dir"; mkdir -p "$dir"
    for part in trap weight808 essentials; do unzip -q -o "$tmp/$part.zip" -d "$dir/$part" -x '__MACOSX/*' '*.DS_Store'; done
    python3 "$(dirname "$0")/make_kits.py" "$dir" ;;
  *) echo "Usage: bash scripts/get_sounds.sh piano|orchestra|vsco|hiphop|keys|minifreak"; exit 1 ;;
esac
if [ -n "${url:-}" ]; then
  mkdir -p "$dir"
  curl -fSL --retry 3 "$url" | tar xz --strip-components=1 -C "$dir"
fi
find "$dir" -name '*.sfz' ! -path '*/__MACOSX/*' -printf '%P\n' | sort
