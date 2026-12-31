#!/bin/bash
# Large SFZ instruments, fetched when a session needs them (too big for the setup script).
# Usage: bash scripts/get_sounds.sh piano|orchestra      Play them with the pysfizz Python package.
set -euo pipefail
case "${1:-}" in
  piano)     url=https://github.com/sfzinstruments/SalamanderGrandPiano/archive/refs/heads/master.tar.gz ;;  # 0.7 GB, CC BY 3.0
  orchestra) url=https://github.com/sgossner/VSCO-2-CE/archive/refs/heads/SFZ.tar.gz ;;                      # 2.2 GB, CC0
  *) echo "Usage: bash scripts/get_sounds.sh piano|orchestra"; exit 1 ;;
esac
mkdir -p "/opt/sfz/$1"
curl -fSL --retry 3 "$url" | tar xz --strip-components=1 -C "/opt/sfz/$1"
find "/opt/sfz/$1" -name '*.sfz' | head -80
