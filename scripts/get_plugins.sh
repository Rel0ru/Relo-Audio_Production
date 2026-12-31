#!/bin/bash
# Extra synths and effects for pedalboard, or the Ardour DAW, fetched when a session needs them.
# Usage: bash scripts/get_plugins.sh          nine free plugins into /opt/plugins (about 180 MB of downloads)
#        bash scripts/get_plugins.sh ardour   Ardour 8 plus the Calf effects, from Ubuntu's packages
# Load the plugins with scripts/plugins.py. Drive Ardour with scripts/ardour_mix.py.
set -euo pipefail
if [ "${1:-}" = ardour ]; then
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends ardour calf-plugins >/dev/null
  ardour8-export --version | head -1
  exit 0
elif [ -n "${1:-}" ]; then
  echo "Usage: bash scripts/get_plugins.sh [ardour]"; exit 1
fi

DEST=/opt/plugins
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
mkdir -p "$DEST/presets"
command -v 7z >/dev/null || { apt-get update -qq; apt-get install -y -qq p7zip-full >/dev/null; }

get() { # checksum, address
  local file="$TMP/${2##*/}" out="$TMP/x-${2##*/}"
  curl -fsSL --retry 3 -o "$file" "$2"
  echo "$1  $file" | sha256sum -c --quiet
  case "$file" in *.deb) dpkg-deb -x "$file" "$out" ;; *) 7z x -y -bso0 -bsp0 -o"$out" "$file" ;; esac
  find "$out" -name '*.vst3' -type d -prune -exec cp -r {} "$DEST/" \;
}
GH=https://github.com
get 003839477e43ccaf84fe49df6e7f76c83c7978f99a612ec2d6d97c5bea62cd4e $GH/TheWaveWarden/odin2/releases/download/v2.4.2/Odin2.4.2Linux.zip &
get 72b60c83cf6426337031df744c34a047104a9d95f1feaf6cd048ecfa39f74c96 $GH/surge-synthesizer/OB-Xf/releases/download/v1.0.3/ob-xf-Linux-v1.0.3.zip &
get a012f014db906ff76682ab07f7df387bac86589c2369b4f06a7374f25a01aaa7 $GH/sjoerdvankreel/firefly-synth-2/releases/download/v2.1.3/FireflySynth2-linux-vst3-Release.zip &
get 2c1328c65bd4af1c188f96d088d71527eccbdc5c434cafe57c8352f53969bb2f $GH/Chowdhury-DSP/ChowKick/releases/download/v1.2.0/ChowKick-Linux-x64-1.2.0.deb &
get 71aaae1c454ac83ac16b248d4cc99c12bf6d11452a87376fcb6b1e79060e3a5c $GH/jatinchowdhury18/AnalogTapeModel/releases/download/v2.11.4/ChowTapeModel-Linux-x64-2.11.4.deb &
get 2bac3d0c4237e8c22c4274b6d5b59fe6329fcae72864f81b5830393eff354fc1 $GH/asb2m10/dexed/releases/download/v1.0.1/Dexed-1.0.1-lnx.zip &
get d390fd0e3a432a94191c556b7a49d1b61affd0a3b5cf02b41b5bcbaf179c8a24 $GH/jerryuhoo/Fire/releases/download/v2.0.0/Fire-2.0.0-Linux.zip &
get 06d02c5560805ddb72692d3d9d472eca8a4e2e40bdf0fdffa58a54dcdcd652e2 $GH/ManasWolrd/dev-plugins/releases/download/VitalReverb@0.2.6/VitalReverb-v0.2.6-linux.zip &
get ec42b59eae3fb5c8794c4fcc4ffbc3470e61cfa438f1988b71ace350ff1c0f1d $GH/lsp-plugins/lsp-plugins/releases/download/1.2.38/lsp-plugins-1.2.38-Linux-x86_64.7z &

# Factory presets live in the synths' source repositories, not in the Linux downloads
presets() { # repository, commit, folder, name
  git clone -q --filter=blob:none --no-checkout "$GH/$1" "$TMP/$4"
  mkdir -p "$DEST/presets/$4"
  git -C "$TMP/$4" archive "$2" "$3" | tar x -C "$DEST/presets/$4" --strip-components="$(awk -F/ '{print NF}' <<<"$3")"
}
presets TheWaveWarden/odin2 4723479007927420cfd46469145afa9940b7c700 "assets/Soundbanks/Factory Presets" odin2 &
presets surge-synthesizer/OB-Xf 598d372983d97c372123e60842346015eb87af8e "assets/installer/Surge Synth Team/OB-Xf/Patches" ob-xf &
fail=0; for job in $(jobs -p); do wait "$job" || fail=1; done
ls -d "$DEST"/*.vst3
echo "Presets: $(find "$DEST/presets/odin2" -name '*.odin' | wc -l) Odin 2, $(find "$DEST/presets/ob-xf" -name '*.fxp' | wc -l) OB-Xf"
exit $fail
