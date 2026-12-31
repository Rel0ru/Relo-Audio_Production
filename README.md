General-purpose audio production and analysis workspace — Claude Code cloud environment `Audio Production`.

## Layout

| Path | Contents |
|---|---|
| `input/` | Source audio for the current session (git-ignored) |
| `output/` | Results, one folder per input file (git-ignored) |
| `scripts/` | Command-line tools |
| `environment/setup.sh` | Copy of the `Audio Production` environment setup script |
| `/opt/essentia-models/` | Essentia models, downloaded by the setup script (outside the repo) |
| `/opt/surge/` | Surge XT synth and about 3,000 presets, downloaded by the setup script |
| `/opt/soundfonts/` | GeneralUser GS soundfont; FluidR3 is in `/usr/share/sounds/sf2/` |

Audio files are not committed. The container is discarded after a session, so results reach you as files sent in the conversation.

## Environment

The setup script that actually runs is the one stored on the `Audio Production` environment (session title bar → environment menu → Edit). `environment/setup.sh` mirrors it so changes are versioned; update both together. The script installs ffmpeg, sox, rubberband, librosa, pedalboard, pyloudnorm, essentia-tensorflow, CPU-only PyTorch, transformers and demucs, plus the MIDI tools (fluidsynth, mido, pretty_midi, music21, DawDreamer, pysfizz, Surge XT and two soundfonts), then writes a pass/fail report to `/var/log/audio-env-report.txt`, which the SessionStart hook prints.

## Scripts

### `scripts/analyze.py`

```
python3 scripts/analyze.py input/song.wav [--out output/] [--top 5] [--no-models]
```

Writes `output/<name>/analysis.json` and `output/<name>/spectrogram.png`:

- Integrated loudness (LUFS), sample peak (dBFS) and 4× oversampled true peak (dBTP)
- Tempo (Essentia RhythmExtractor2013; confidence runs 0 to about 5.3 and is near 0 for clips under ~10 s)
- Key (Essentia KeyExtractor, EDMA profile)
- Top tags from the Discogs-EffNet classifiers: genre (400 Discogs styles), mood/theme, instrument, danceability, voice vs. instrumental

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

`bash scripts/get_sounds.sh piano` fetches the Salamander Grand Piano (0.7 GB, CC BY 3.0). `orchestra` fetches VSCO 2 CE (2.2 GB, CC0). Both are SFZ instruments for `pysfizz`.
