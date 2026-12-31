#!/bin/bash
set -uo pipefail

echo "=== Starting audio environment setup ==="
# archive.ubuntu.com often returns 503/504 here; the Azure mirror serves the same packages over HTTPS
sed -i -E 's#http://(archive|security)\.ubuntu\.com/ubuntu/?#https://azure.archive.ubuntu.com/ubuntu/#g' \
  /etc/apt/sources.list.d/ubuntu.sources 2>/dev/null
apt_update() {
  for i in 1 2 3; do
    apt-get update -o Acquire::Retries=3 && apt-cache show rubberband-cli >/dev/null 2>&1 && return 0
    sleep 10
  done
  return 1
}
apt_update &
APT_UPDATE_PID=$!
# uv does the same installs as pip in a fraction of the time, which keeps this script under the 5-minute cache limit
if command -v uv >/dev/null; then
  pyget() { uv pip install --system --break-system-packages --index-strategy unsafe-best-match "$@"; }
else
  pyget() { pip install --break-system-packages --no-cache-dir "$@"; }
fi
pyget numpy scipy librosa soundfile pedalboard pypdf mutagen pyloudnorm matplotlib \
  mido pretty_midi music21 dawdreamer pysfizz &
PIP_LIGHT_PID=$!

# Surge XT (synth plus about 3,000 presets, 350 MB download) and the GeneralUser GS soundfont
fetch_sounds() {
  mkdir -p /opt/surge /opt/soundfonts
  [ -d /opt/surge/share/surge-xt ] || curl -fsSL --retry 3 \
    https://github.com/surge-synthesizer/releases-xt/releases/download/1.3.4/surge-xt-linux-x86_64-1.3.4.tar.gz \
    | tar xz -C /opt/surge --wildcards '*lib/vst3/Surge XT.vst3*' '*share/surge-xt*' || return 1
  [ -s /opt/soundfonts/GeneralUser-GS.sf2 ] || curl -fsSL --retry 3 -o /opt/soundfonts/GeneralUser-GS.sf2 \
    https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2
}
fetch_sounds &
SOUNDS_PID=$!

# Essentia pretrained models (Discogs-EffNet embeddings + classifier heads), downloaded in parallel
MODELS=/opt/essentia-models
mkdir -p "$MODELS"
fetch_models() {
  local BASE=https://essentia.upf.edu/models f
  for f in feature-extractors/discogs-effnet/discogs-effnet-bs64-1.pb \
    $(for h in genre_discogs400 mtg_jamendo_moodtheme mtg_jamendo_instrument danceability voice_instrumental; do
        echo classification-heads/$h/$h-discogs-effnet-1.pb classification-heads/$h/$h-discogs-effnet-1.json; done); do
    [ -s "$MODELS/$(basename "$f")" ] || curl -fsSL --retry 3 "$BASE/$f" -o "$MODELS/$(basename "$f")" || return 1
  done
}
fetch_models &
MODELS_PID=$!

wait "$APT_UPDATE_PID" && echo "PASS: apt update" || echo "WARN: apt update failed"
apt-get install -y -o Acquire::Retries=3 ffmpeg sox libsox-fmt-all rubberband-cli libsndfile1 \
  libsndfile1-dev libfftw3-dev libsamplerate0 libsamplerate0-dev libasound2-dev poppler-utils \
  fluidsynth fluid-soundfont-gm &
APT_INSTALL_PID=$!
wait "$PIP_LIGHT_PID" && echo "PASS: light Python packages" || echo "WARN: light Python packages failed"
wait "$APT_INSTALL_PID" && echo "PASS: system packages" || echo "WARN: system packages failed"

echo "=== Installing essentia-tensorflow, CPU-only PyTorch, transformers, demucs ==="
pyget essentia-tensorflow || echo "WARN: essentia-tensorflow failed"
pyget torch torchaudio \
  --index-url https://download.pytorch.org/whl/cpu || echo "WARN: torch/torchaudio failed"
pyget transformers || echo "WARN: transformers failed"
pyget demucs \
  --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple \
  || echo "WARN: demucs failed"
wait "$MODELS_PID" && echo "PASS: essentia models" || echo "WARN: essentia model download failed"
wait "$SOUNDS_PID" && echo "PASS: Surge XT and soundfont" || echo "WARN: Surge XT or soundfont download failed"

chk() { if eval "$2" >/dev/null 2>&1; then echo "PASS: $1"; else echo "FAIL: $1"; fi; }
CUDA_RE='nvidia-|cudnn|cublas|cufft|curand|cusolver|cusparse|nccl'
{
  echo "=== Verifying system tools ==="
  for t in ffmpeg sox rubberband fluidsynth; do chk "$t" "command -v $t"; done
  chk poppler-utils "command -v pdftotext"
  echo; echo "=== Verifying Python packages ==="
  chk "python audio libs" "python3 -c 'import numpy, scipy, librosa, soundfile, pedalboard, pyloudnorm, matplotlib'"
  chk "MIDI and synth libs" "python3 -c 'import mido, pretty_midi, music21, dawdreamer, pysfizz'"
  chk "Surge XT loads" "python3 -c 'import pedalboard; pedalboard.load_plugin(\"/opt/surge/lib/vst3/Surge XT.vst3\")'"
  chk "Surge XT presets" "[ \$(find /opt/surge/share -name '*.fxp' | wc -l) -gt 2500 ]"
  chk "soundfonts" "[ -s /opt/soundfonts/GeneralUser-GS.sf2 ] && [ -s /usr/share/sounds/sf2/FluidR3_GM.sf2 ]"
  chk essentia "python3 -c 'import essentia.standard'"
  chk "essentia-tensorflow" "TF_CPP_MIN_LOG_LEVEL=3 python3 -c 'import essentia.standard as es; es.TensorflowPredictEffnetDiscogs'"
  chk "essentia models (11 files)" "[ \$(ls $MODELS | wc -l) -ge 11 ]"
  chk pypdf "python3 -c 'import pypdf'"
  chk mutagen "python3 -c 'import mutagen'"
  python3 -c "import torch; print('torch:', torch.__version__)" 2>/dev/null
  chk torch/torchaudio "python3 -c 'import torch, torchaudio'"
  chk transformers "python3 -c 'import transformers'"
  chk "demucs CLI" "python3 -m demucs --help"
  echo; echo "=== Checking PyTorch CUDA status ==="
  python3 -c "import torch; print('torch CUDA:', torch.version.cuda or 'none')" 2>/dev/null \
    || echo "WARN: could not inspect torch CUDA status"
  echo; echo "=== Checking for CUDA/NVIDIA packages ==="
  if pip list 2>/dev/null | grep -Ei "$CUDA_RE" >/dev/null; then
    echo "WARN: CUDA/NVIDIA packages present"; pip list 2>/dev/null | grep -Ei "$CUDA_RE"
  else
    echo "PASS: no CUDA/NVIDIA packages"
  fi
  echo; df -h /; echo "setup took ${SECONDS}s"
} | tee /var/log/audio-env-report.txt

exit 0
