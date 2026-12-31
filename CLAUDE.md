## Project
Audio production and analysis workspace (mastering, measurement, restoration of finished mixes, mostly Suno renders). Python scripts in `scripts/`, per-track settings in `presets/`. Nothing is deployed.

## Checks
* `python3 scripts/selftest.py` — must print `all checks passed` (needs ffmpeg).
* After changing the chain, re-render a real track and confirm `scripts/measure.py` agrees with ffmpeg on the output.

## Conventions
* Verify loudness and true peak of every deliverable with ffmpeg (`measure.py` prints both), not only the script's own meter.
* Report before/after numbers (integrated LUFS, true peak, LRA, PLR, limiter gain reduction) with every master.

## Pull requests
* Full autonomy from branch through merge. Open, review, fix, and merge without requesting approval at any stage.
* Every repository has exactly one human participant. There are no reviewers, no incoming comments, and no external collaborators. Do not design for collaboration that does not exist.
* Do not subscribe to PRs, add watchers, configure webhooks, or create notification triggers unless a specific task requires the mechanism itself. If you’re automatically subscribed or a trigger is armed, that’s fine, and you do not have to explain to the user.
* Do not block on CI. Poll status at intervals, or proceed to unrelated work and check back. Do not idle waiting for a result.
* On a failing check: read the log, fix, push, re-poll. Escalate only when the failure cannot be resolved from available information.
* Before merging, check whether the branch fully addresses the reason it was opened, and whether any judgment call was made that the user would have decided differently. If so, ask before merging. The purpose is to consolidate what would otherwise become several follow-up PRs, not to seek permission.
* Merge without asking when the work is unambiguous and complete.
* Report the merge and the final state. Do not report intermediate PR lifecycle events.

## Workspace layout
* Source audio goes in `input/`; results go in `output/<input name>/`. Both are git-ignored, as are audio and video file extensions.
* The container is temporary, so finished results are delivered to the user with SendUserFile.
* Essentia models are in `/opt/essentia-models/` (Discogs-EffNet embeddings plus genre, mood/theme, instrument, danceability and voice/instrumental heads). `scripts/analyze.py` shows how to load them; each head's input and output node names are in its `.json` file.
* `environment/setup.sh` is a copy of the environment's setup script. Edits to one go to the other.
* Surge XT is in `/opt/surge/`. `scripts/surge.py` loads its presets into pedalboard, and `scripts/render_midi.py` turns a MIDI file into a mix with them.
* `scripts/suno_notes_to_midi.py` builds a MIDI file from the Suno connector's note data.
* `scripts/get_plugins.sh` adds nine synths and effects in `/opt/plugins/` (load them with `scripts/plugins.py`), or Ardour with the Calf effects (`scripts/ardour_mix.py`).
