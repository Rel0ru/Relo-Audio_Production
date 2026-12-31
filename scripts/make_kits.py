#!/usr/bin/env python3
"""Turn the packs from `get_sounds.sh hiphop` into instruments for render_midi.py (that script runs this one).

Drum kits become SFZ files on the standard MIDI drum notes. 808s get their real pitch measured, so they play in tune.
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

# MIDI drum note: (folder or file-name start in the trap pack, folder in the hip-hop essentials pack)
NOTES = {36: ("Kick_", "Kcks"), 38: ("Snare_0", "Snares"), 39: ("Clap_", "Claps"), 40: ("Snare_Clap", "Snares"), 42: ("ClosedHat", "Hats"),
         46: ("OpenHat", "Hats"), 49: ("Cymbal", "Cymbals"), 45: ("Tom_", "Percussion"), 47: ("Tom_", "Percussion"), 50: ("Tom_", "Percussion"),
         37: ("Rimshot", "Percussion"), 56: ("Perc_", "Percussion"), 70: ("Shaker", "Percussion")}
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def seconds(path):
    return sf.info(path).duration


def pitch(path):
    """MIDI pitch (with decimals) of an 808's sustain, or None when it falls or wobbles (most of the pack does, by design)."""
    data, rate = sf.read(path, always_2d=True)
    mono = data.mean(1)
    start = int(np.argmax(np.abs(mono) > 0.1 * np.abs(mono).max())) + rate // 20
    found = []
    for i in range(5):
        part = mono[start + i * rate // 4:start + (i + 1) * rate // 4]
        if len(part) < rate // 5 or np.abs(part).max() < 0.02 * np.abs(mono).max():
            break
        size = 1 << 19
        power = np.abs(np.fft.rfft(part * np.hanning(len(part)), size)) ** 2
        freq = np.fft.rfftfreq(size, 1 / rate)
        band = (freq > 27) & (freq < 200)
        peak = freq[band][np.argmax(power[band])]
        near = (freq > peak * 0.9) & (freq < peak * 1.1)
        if peak < 28 or power[near].sum() < 0.6 * power[band].sum():
            return None
        found.append(69 + 12 * np.log2(peak / 440))
    return float(np.mean(found[:2])) if len(found) > 2 and max(found) - min(found) < 0.4 else None


def region(note, path, root, extra=""):
    return f"<region> key={note} pitch_keycenter={note} sample={path.relative_to(root)} loop_mode=one_shot {extra}\n"


def kits(root):
    trap = sorted(root.glob("trap/**/Drum_Hits/*.wav"))
    ess = {p.name: sorted(p.glob("*.wav")) for p in root.glob("essentials/**/Drum Hits/*") if p.is_dir()}
    hats = sorted(ess["Hats"], key=seconds)
    ess_hats = {42: hats[:len(hats) // 2], 46: hats[-len(hats) // 3:]}
    for i in range(8):
        for name, choose in (("trap", lambda n, k: [p for p in trap if p.name.startswith(k[0])]),
                             ("hiphop", lambda n, k: ess_hats.get(n, ess[k[1]]))):
            text = "<global> ampeg_release=0.3 amp_veltrack=70\n"
            for order, (note, keys) in enumerate(NOTES.items()):
                files = choose(note, keys)
                step = i + (order if note in (40, 45, 47, 50, 37, 56, 70) else 0)
                text += region(note, files[step % len(files)], root, "group=1 off_by=1" if note in (42, 46) else "")
            text += region(35, choose(36, NOTES[36])[(i + 1) % len(choose(36, NOTES[36]))], root)
            (root / f"{name}-kit-{i + 1}.sfz").write_text(text)


def basses(root):
    for folder in (p for p in root.glob("essentials/**/Multis/*") if p.is_dir()):
        found = []
        for path in sorted(folder.glob("*.wav")):
            tag = path.stem.split()[-1]
            found.append([NAMES.index(tag[:-1]) + 12 * int(tag[-1]) + 12, path])
        found.sort(key=lambda f: f[0])
        text = "<global> ampeg_release=0.08\n"
        for j, (key, path) in enumerate(found):
            low = 0 if j == 0 else (found[j - 1][0] + key) // 2 + 1
            high = 127 if j == len(found) - 1 else (key + found[j + 1][0]) // 2
            text += f"<region> lokey={low} hikey={high} pitch_keycenter={key} sample={path.relative_to(root)}\n"
        (root / f"bass-{folder.name.lower().replace(' ', '-')}.sfz").write_text(text)


def subs(root):
    table = {}
    for path in sorted(root.glob("weight808/**/*.wav")):
        root_note = pitch(path)
        if root_note:
            table[path.stem.replace("808W_", "").replace("OneShot_", "").lower()] = [str(path.relative_to(root)), round(root_note, 2),
                                                                                  round(seconds(path), 2)]
    (root / "808.json").write_text(json.dumps(table, indent=1))
    return table


if __name__ == "__main__":
    home = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/sfz/hiphop")
    kits(home)
    basses(home)
    found = subs(home)
    print(f"{len(list(home.glob('*kit*.sfz')))} drum kits, {len(list(home.glob('bass-*.sfz')))} basses, {len(found)} tuned 808s")
