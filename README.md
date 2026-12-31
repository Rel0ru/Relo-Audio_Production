General-purpose audio production and analysis workspace — Claude Code cloud environment `Audio Production`.

## Layout

| Path | Contents |
|---|---|
| `input/` | Source audio for the current session (git-ignored) |
| `output/` | Results, one folder per input file (git-ignored) |
| `scripts/` | Command-line tools |
| `presets/` | Per-track mastering settings for `master.py` |
| `environment/setup.sh` | Copy of the `Audio Production` environment setup script |
| `/opt/essentia-models/` | Essentia models, downloaded by the setup script (outside the repo) |
| `/opt/surge/` | Surge XT synth and about 3,000 presets, downloaded by the setup script |
| `/opt/plugins/` | Nine more synths and effects, only after `scripts/get_plugins.sh` has run |
| `/opt/soundfonts/` | GeneralUser GS soundfont; FluidR3 is in `/usr/share/sounds/sf2/` |

Audio files are not committed. The container is discarded after a session, so results reach you as files sent in the conversation.

## Environment

The setup script that actually runs is the one stored on the `Audio Production` environment (session title bar → environment menu → Edit). `environment/setup.sh` mirrors it so changes are versioned; update both together. The script installs ffmpeg, sox, rubberband, librosa, pedalboard, pyloudnorm, essentia-tensorflow, CPU-only PyTorch, transformers and demucs, plus the MIDI tools (fluidsynth, mido, pretty_midi, music21, DawDreamer, pysfizz, Surge XT and two soundfonts), then writes a pass/fail report to `/var/log/audio-env-report.txt`, which the SessionStart hook prints.

## Scripts

Everything the scripts need is preinstalled in the `Audio Production` environment. `master.py`, `measure.py` and `selftest.py` use only `ffmpeg`/`ffprobe`, `numpy`, `scipy`, `soundfile`, `numba` and `mutagen`; `analyze.py` also uses `librosa`, `pyloudnorm`, `matplotlib` and Essentia.

### `scripts/analyze.py`

```
python3 scripts/analyze.py input/song.wav [--out output/] [--top 5] [--no-models]
```

Writes `output/<name>/analysis.json` and `output/<name>/spectrogram.png`:

- Integrated loudness (LUFS), sample peak (dBFS) and 4× oversampled true peak (dBTP)
- Tempo (Essentia RhythmExtractor2013; confidence runs 0 to about 5.3 and is near 0 for clips under ~10 s)
- Key (Essentia KeyExtractor, EDMA profile)
- Top tags from the Discogs-EffNet classifiers: genre (400 Discogs styles), mood/theme, instrument, danceability, voice vs. instrumental

### `scripts/master.py` — mastering chain

```
python3 scripts/master.py INPUT [--preset presets/NAME.json] [--target-lufs -10] [--ceiling-dbtp -1] \
    [--out-dir DIR] [--name NAME] [--title TITLE] [--no-mp3] [--codec-check]
```

Takes any file ffmpeg can decode (MP3, WAV, FLAC, …) at its native sample rate and writes:

- `NAME.wav` — 24-bit PCM with TPDF dither, title/artist tags
- `NAME.mp3` — 320 kbps CBR, ID3 tags (lyrics, cover art, comments, source URL) copied from the source when it is an MP3, title replaced by `--title`. Encoder/length frames and C2PA manifests are not copied: a C2PA manifest's hash binding covers the original audio bytes and would fail validation on the re-encoded file.
- `NAME_report.json` — settings, resolved thresholds, before/after loudness, ffmpeg cross-check, per-stage gain-reduction statistics

Processing order:

1. Subsonic high-pass (20 Hz, 4th-order Butterworth)
2. Static EQ from the preset (RBJ peak / shelf biquads)
3. Low-band compressor below 85 Hz on a zero-phase complementary split (inactive bands reconstruct the input exactly)
4. Dynamic cut on 5–11 kHz (zero-phase band; only acts above its threshold — sibilance and hi-hat spikes)
5. Glue compressor (broadband, stereo-linked, 100 Hz sidechain high-pass)
6. Gain search to the integrated-loudness target, optional 4x-oversampled soft clipper, then a lookahead true-peak limiter (4x-oversampled detection, hold, exponential release)
7. Raised-cosine fade-in/out (default 5 ms / 50 ms anti-click; a preset can lengthen the fade-out to tidy a cut-off tail)

Compressor thresholds are percentiles of each detector's level over the non-silent part of the track, so presets transfer between songs; the dBFS values actually used are in the report. Everything not set in a preset comes from `DEFAULTS` in `master.py`.

`--codec-check` encodes the master to AAC 256k/128k, Vorbis 160k/96k, Opus 128k and MP3 320k, decodes each, and reports the decoded true peak (ffmpeg, 192 kHz) so the ceiling can be confirmed for streaming transcodes.

Outputs go to `output/<input name>/` by default, next to `analyze.py`'s results for the same file. `--out-dir` replaces that whole path.

### `scripts/measure.py` — loudness meter

```
python3 scripts/measure.py FILE [FILE ...]
```

ITU-R BS.1770-4 integrated loudness, EBU R128 loudness range, max momentary/short-term loudness, 4x-oversampled true peak, sample peak and PLR, printed next to ffmpeg's `ebur128` results as an independent check.

### `scripts/selftest.py` — checks

```
python3 scripts/selftest.py
```

Synthetic-signal checks: EBU Tech 3341 sine levels, agreement with ffmpeg on gated noise, true-peak accuracy, EQ gains, exact split reconstruction, gain-computer curve, limiter ceiling guarantee, clipper transparency, fades, 24-bit write round trip.

### `scripts/render_midi.py`

```
python3 scripts/render_midi.py song.mid [--from-bar 17 --to-bar 32] [--stems]
python3 scripts/render_midi.py song.mid --write-map sounds.json   # edit this, then:
python3 scripts/render_midi.py song.mid --map sounds.json
```

Plays each MIDI track through Surge XT presets, plays drums through a soundfont, ducks the parts under the kick, and writes `output/<name>/mix.wav` and `mix.mp3`. The map file sets the preset, level, octave, filters, delay and reverb for every track.

### `scripts/surge.py`

`python3 scripts/surge.py pluck` lists the presets with "pluck" in the name. `surge.load("Leads/Butter")` returns the synth with that preset for use in Python.

### `scripts/suno_notes_to_midi.py`

Joins note data from the Suno connector's `audio-listen` tool into one MIDI file, with the tempo and bar lines worked out from the notes. The question to ask Suno is at the top of the script.

### `scripts/get_sounds.sh`

Fetches sampled instruments into `/opt/sfz/`. Use them as `"sfz"` layers in a `render_midi.py` map, for example `"orchestra/Vocals/choir-MIXED-sustain"`.

- `piano`: Salamander Grand Piano (0.7 GB, CC BY 3.0)
- `orchestra`: Virtual Playing Orchestra 3.3 (0.6 GB, free for any music, no credit needed). Strings, brass, woodwinds, percussion, celesta and choir, solo and section, with sustain, staccato, accent, pizzicato and tremolo.
- `vsco`: VSCO 2 CE (2.2 GB, CC0). Adds harp, organ, marimba, upright piano and muted brass.
- `hiphop`: three MusicRadar packs (trap, 808 weight, hip-hop essentials; 0.4 GB, royalty-free in music, but the files may not be shared). `scripts/make_kits.py` turns them into 16 drum kits (`"sfz": "hiphop/trap-kit-1"` to `trap-kit-8` and `hiphop-kit-1` to `hiphop-kit-8`, on the standard MIDI drum notes), three basses, and eight 808s that hold their pitch. The loops stay as WAVs in the same folder.
- `minifreak`: five long, moving pads sampled from an Arturia MiniFreak by SHLD Music (0.3 GB, royalty-free in music; the zip's licence bars sharing or reselling the sounds themselves), for example `"minifreak/Presets/LushValley"`. The same folder has the original MiniFreak presets.
- `keys`: Rhodes, Wurlitzer, Pianet T and CP80 (40 MB). The Rhodes is free in any music; the other three are CC BY 3.0, so credit Greg Sullivan.

An 808 layer is `{"808": "srca-06"}`. It plays one note at a time, and a note that starts before the last one ends slides to its pitch (`"glide"` sets the seconds). Phone speakers cannot play the sub, so add a second layer with `"drive": 28, "cut": 130` to make the line audible on them.

### `scripts/get_plugins.sh` and `scripts/plugins.py`

`bash scripts/get_plugins.sh` fetches nine free VST3 plugins in a few seconds (about 180 MB, checksums verified): the synths Odin 2, OB-Xf, Firefly Synth 2, Dexed and ChowKick, and the effects ChowTapeModel, Fire, VitalReverb and LSP (199 effects in one bundle).

```
python3 scripts/plugins.py odin2 brass     # presets with "brass" in the name
python3 scripts/plugins.py lsp compressor  # effects in the LSP bundle
python3 scripts/plugins.py --test          # load all nine and put sound through them
```

`plugins.load("odin2", "Leads/Synth Brass")` returns a pedalboard plugin. Presets: 260 for Odin 2, 621 for OB-Xf, 1,056 for Dexed, 5 for ChowKick. In a `render_midi.py` map, add `"plugin": "odin2"` to a layer to use one of them instead of Surge. Fire takes about 30 s to load and Firefly about 18 s. LSP's equalizers, delays and convolution reverbs do nothing until a control is set.

### `scripts/ardour_mix.py`

Mixes WAV stems in Ardour with no screen, with gains and LV2 effects per track. Install with `bash scripts/get_plugins.sh ardour`, which adds the Calf effects too; pedalboard cannot load those because they are LV2 only. `--plugins` and `--controls` list what is available, and the settings format is at the top of the script. Ubuntu's Ardour 8.4 exports are unreliable without a screen (stalls, crashes, and about 1 wrong mix in 20), so the script exports until two results match. That takes about 35 s for a 3:25 song.

## Presets

`presets/*.json` hold per-track overrides of `DEFAULTS` (any subset of keys). `presets/proportion.json` is the setting used for "Proportion".
