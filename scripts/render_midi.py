#!/usr/bin/env python3
"""Play a MIDI file through Surge XT presets and a soundfont drum kit, then mix it to MP3 and WAV.

Usage:
  python3 scripts/render_midi.py song.mid                    # pick sounds from the track names
  python3 scripts/render_midi.py song.mid --write-map m.json # save those choices to edit
  python3 scripts/render_midi.py song.mid --map m.json [--from-bar 17 --to-bar 32] [--stems]

Each track in the map holds a list of layers. A layer is a Surge preset ("preset") or a General MIDI
soundfont ("soundfont"). Add "plugin" ("odin2", "ob-xf", "dexed", "chowkick") to take the preset from a synth in
plugins.py instead of Surge, or use "sfz" for an instrument from get_sounds.sh ("orchestra/Strings/all-strings-SEC-sustain").
Use "808" for a tuned, sliding 808 from get_sounds.sh hiphop: srca-06 (clean), a-07, b-07, c-07, d-06, d-07, e-07 or srcb-03.
Layers also accept any of: gain (dB), octave, highpass, lowpass (Hz), drive (dB), cut (Hz, a highpass after the drive), delay, reverb (0-1),
duck (0-1, how far the kick pushes it down).
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import mido
import numpy as np
import pedalboard as pb
import pyloudnorm
import soundfile as sf

sys.path.insert(0, str(Path(__file__).parent))
import plugins
import surge

SR = 44100
SOUNDFONT = "/opt/soundfonts/GeneralUser-GS.sf2"
SFZ = Path("/opt/sfz")
DEFAULTS = {
    "drums": [{"soundfont": SOUNDFONT, "gain": 0}],
    "bass": [{"preset": "Basses/Sub 3", "octave": 1, "lowpass": 110, "gain": -3, "duck": 0.75},
             {"preset": "Basses/Saw Lo-Fi", "octave": 1, "highpass": 80, "lowpass": 2600, "drive": 8, "gain": -4, "duck": 0.7}],
    "pad": [{"preset": "Pads/Sawteeth", "highpass": 140, "gain": -9, "duck": 0.6},
            {"preset": "Pads/Flux Capacitor", "highpass": 160, "reverb": 0.2, "gain": -11, "duck": 0.6}],
    "lead": [{"preset": "Leads/Formant Pulse", "highpass": 250, "reverb": 0.18, "gain": -8, "duck": 0.4},
             {"preset": "Leads/Butter", "highpass": 300, "delay": 0.2, "reverb": 0.25, "gain": -14, "duck": 0.4}],
    "vocal": [{"preset": "Leads/Formant Pulse", "highpass": 300, "delay": 0.2, "reverb": 0.35, "gain": -11, "duck": 0.25}],
    "bell": [{"preset": "Plucks/Diamonds", "highpass": 250, "delay": 0.2, "reverb": 0.2, "gain": -11, "duck": 0.3}],
}


def read(path):
    """Tracks as {name: {"drums": bool, "notes": [(start_s, end_s, pitch, velocity)]}}, plus bar starts in seconds."""
    midi = mido.MidiFile(path)
    tempos, sig = [(0, 500000)], (4, 4)
    for track in midi.tracks:
        tick = 0
        for m in track:
            tick += m.time
            if m.type == "set_tempo":
                tempos = [t for t in tempos if t[0] != tick] + [(tick, m.tempo)]
            elif m.type == "time_signature":
                sig = (m.numerator, m.denominator)
    tempos.sort()

    def sec(tick):
        total, (prev, tempo) = 0.0, tempos[0]
        for at, new in tempos[1:]:
            if at >= tick:
                break
            total += mido.tick2second(at - prev, midi.ticks_per_beat, tempo)
            prev, tempo = at, new
        return total + mido.tick2second(tick - prev, midi.ticks_per_beat, tempo)

    tracks, last = {}, 0
    for i, track in enumerate(midi.tracks):
        tick, held, notes, drums = 0, {}, [], False
        for m in track:
            tick += m.time
            if m.type == "note_on" and m.velocity:
                held.setdefault((m.channel, m.note), []).append((tick, m.velocity))
                drums |= m.channel == 9
            elif m.type in ("note_off", "note_on") and held.get((m.channel, m.note)):
                start, vel = held[(m.channel, m.note)].pop(0)
                notes.append((sec(start), sec(max(tick, start + 1)), m.note, vel))
                last = max(last, tick)
        if notes:
            name = track.name.strip() or f"Track {i}"
            while name in tracks:
                name += "'"
            tracks[name] = {"drums": drums, "notes": sorted(notes)}
    bar = midi.ticks_per_beat * 4 * sig[0] // sig[1]
    return tracks, [sec(b * bar) for b in range(last // bar + 2)]


def pick(name, track):
    low = name.lower()
    if track["drums"]:
        return DEFAULTS["drums"]
    for words, kind in ((("bass", "808"), "bass"), (("pad", "chord", "string", "organ"), "pad"), (("vocal", "vox", "choir"), "vocal"),
                        (("bell", "pluck", "piano", "arp"), "bell")):
        if any(w in low for w in words):
            return DEFAULTS[kind]
    pitches = sorted(n[2] for n in track["notes"])
    return DEFAULTS["bass" if pitches[len(pitches) // 2] < 45 else "lead"]


def play_808(layer, track, length, shift):
    """One note at a time, like a real 808 line. A note that starts before the last one ends slides to its pitch instead of hitting again."""
    home = SFZ / "hiphop"
    file, root, _ = json.loads((home / "808.json").read_text())[layer["808"]]
    data, rate = sf.read(home / file, always_2d=True)
    data = np.repeat(data, 2, 1)[:, :2].T if data.shape[1] == 1 else data[:, :2].T
    audio, notes = np.zeros((2, int(length * SR))), sorted(track["notes"])
    lines = []
    for n in notes:
        if lines and n[0] < lines[-1][-1][1] - 0.01:
            lines[-1].append(n)
        else:
            lines.append([n])
    for i, line in enumerate(lines):
        begin = line[0][0]
        end = min(max(n[1] for n in line) + 0.05, lines[i + 1][0][0] if i + 1 < len(lines) else length, length)
        t = np.arange(int((end - begin) * SR)) / SR
        pitch = np.full(len(t), line[0][2] + shift, float)
        for a, b in zip(line, line[1:]):
            pitch += (b[2] - a[2]) * np.clip((t - (b[0] - begin)) / layer.get("glide", 0.08), 0, 1)
        at = np.cumsum(2 ** ((pitch - root) / 12)) * rate / SR
        fade = np.minimum(1, (len(t) - np.arange(len(t))) / (0.012 * SR)) * (0.4 + 0.6 * line[0][3] / 127)
        where = int(begin * SR)
        for c in range(2):
            part = np.interp(at, np.arange(data.shape[1]), data[c], right=0) * fade
            audio[c, where:where + len(part)] += part[:audio.shape[1] - where]
    return audio.astype("float32")


def play(layer, track, length):
    shift = 12 * layer.get("octave", 0)
    if "soundfont" in layer:
        midi = mido.MidiFile(ticks_per_beat=480)
        out = mido.MidiTrack()
        midi.tracks.append(out)
        events, channel = [], 9 if track["drums"] else 0
        if not track["drums"]:
            out.append(mido.Message("program_change", program=layer.get("program", 0), channel=channel))
        for s, e, p, v in track["notes"]:
            events += [(s, 1, p + shift, v), (e, 0, p + shift, 0)]
        now = 0
        for t, on, p, v in sorted(events):
            tick = round(t * 960)  # 120 BPM at 480 ticks per beat
            out.append(mido.Message("note_on" if on else "note_off", note=p, velocity=v, channel=channel, time=tick - now))
            now = tick
        with tempfile.TemporaryDirectory() as tmp:
            midi.save(f"{tmp}/a.mid")
            subprocess.run(["fluidsynth", "-ni", "-q", "-r", str(SR), "-g", "0.6", "-F", f"{tmp}/a.wav", layer["soundfont"], f"{tmp}/a.mid"],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            audio = sf.read(f"{tmp}/a.wav", always_2d=True)[0].T
    elif "808" in layer:
        audio = play_808(layer, track, length, shift)
    elif "sfz" in layer:
        from pysfizz import Synth

        synth = Synth(sample_rate=SR, block_size=512)
        synth.load_sfz_file(str(SFZ / f"{layer['sfz']}.sfz"))
        audio, keys = np.zeros((2, int(length * SR)), "float32"), set(synth.playable_keys)
        missing = sum(n[2] + shift not in keys for n in track["notes"])
        if missing:
            print(f"  {missing} of {len(track['notes'])} notes are outside the range of {layer['sfz']}; set octave to move them")
        for s, e, p, v in track["notes"]:
            if p + shift in keys:
                note = synth.render_note(p + shift, v, max(e - s, 0.05), e - s + 1.5)[:, :audio.shape[1] - int(s * SR)]
                audio[:, int(s * SR):int(s * SR) + note.shape[1]] += note
    else:
        events = []
        for s, e, p, v in track["notes"]:
            s = max(s, 0.002)  # Surge ignores a note at exactly zero
            events += [mido.Message("note_on", note=p + shift, velocity=v, time=s), mido.Message("note_off", note=p + shift, velocity=0, time=e)]
        synth = plugins.load(layer["plugin"], layer.get("preset")) if "plugin" in layer else surge.load(layer["preset"])
        audio = synth(sorted(events, key=lambda m: m.time), duration=length, sample_rate=SR, num_channels=2)
    n = int(length * SR)
    audio = np.pad(audio[:, :n], ((0, 0), (0, max(0, n - audio.shape[1])))).astype("float32")
    fx = []
    if "highpass" in layer: fx.append(pb.HighpassFilter(layer["highpass"]))
    if "drive" in layer: fx.append(pb.Distortion(layer["drive"]))
    if "cut" in layer: fx += [pb.HighpassFilter(layer["cut"]) for _ in range(3)]  # after the drive: keeps only the harmonics, for small speakers
    if "lowpass" in layer: fx.append(pb.LowpassFilter(layer["lowpass"]))
    if "delay" in layer: fx.append(pb.Delay(layer.get("delay_s", 0.35), 0.3, layer["delay"]))
    if "reverb" in layer: fx.append(pb.Reverb(0.6, wet_level=layer["reverb"], dry_level=0.9))
    if fx:
        audio = pb.Pedalboard(fx)(audio, SR)
    level = np.sqrt((audio ** 2).mean()) + 1e-9
    return audio / level * 0.06 * 10 ** (layer.get("gain", 0) / 20)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("midi", type=Path)
    ap.add_argument("--map", type=Path, help="JSON file with the sounds for each track")
    ap.add_argument("--write-map", type=Path, help="save the chosen sounds here and stop")
    ap.add_argument("--from-bar", type=int, default=1)
    ap.add_argument("--to-bar", type=int)
    ap.add_argument("--stems", action="store_true", help="also save each track on its own")
    ap.add_argument("--out", type=Path, default=Path("output"))
    args = ap.parse_args()

    tracks, bars = read(args.midi)
    sounds = json.loads(args.map.read_text()) if args.map else {n: pick(n, t) for n, t in tracks.items()}
    if args.write_map:
        args.write_map.write_text(json.dumps(sounds, indent=2) + "\n")
        print(f"Wrote {args.write_map}")
        return
    begin = bars[min(max(args.from_bar, 1), len(bars)) - 1]
    end = bars[min(args.to_bar, len(bars) - 1)] if args.to_bar else bars[-1]
    for t in tracks.values():
        t["notes"] = [(s - begin, min(e, end) - begin, p, v) for s, e, p, v in t["notes"] if begin <= s < end]
    length = end - begin + 2.5
    n = int(length * SR)

    duck = np.zeros(n)  # 1 right after a kick, falling to 0
    shape = np.exp(-np.arange(int(0.3 * SR)) / SR * 12)
    for t in tracks.values():
        for s, _, p, _ in t["notes"] if t["drums"] else ():
            if p in (35, 36):
                i = int(s * SR)
                duck[i:i + len(shape)] = np.maximum(duck[i:i + len(shape)], shape[:max(0, n - i)])

    folder = args.out / args.midi.stem
    folder.mkdir(parents=True, exist_ok=True)
    mix = np.zeros((2, n), "float32")
    for name, track in tracks.items():
        if not track["notes"] or not sounds.get(name):
            continue
        stem = sum(play(l, track, length) * (1 - l.get("duck", 0) * duck) for l in sounds[name]).astype("float32")
        mix += stem
        print(f"{name}: {len(track['notes'])} notes, {', '.join(l.get('preset') or l.get('plugin') or l.get('sfz') or l.get('808') or Path(l['soundfont']).stem for l in sounds[name])}", flush=True)
        if args.stems:
            sf.write(folder / f"{name}.wav", stem.T, SR)
    mix = pb.Pedalboard([pb.HighpassFilter(26), pb.Compressor(-14, 1.8, 15, 150)])(mix, SR)
    mix = pb.Pedalboard([pb.Gain(-13 - pyloudnorm.Meter(SR).integrated_loudness(mix.T)), pb.Limiter(-1.5, 100)])(mix, SR)
    mix *= min(1.0, 0.75 / (np.abs(mix).max() + 1e-9))  # headroom for the MP3 encoder
    fade = int(2 * SR)
    mix[:, -fade:] *= np.linspace(1, 0, fade)
    sf.write(folder / "mix.wav", mix.T, SR)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(folder / "mix.wav"), "-b:a", "256k", str(folder / "mix.mp3")], check=True)
    print(f"Wrote {folder}/mix.wav and mix.mp3 ({length:.1f} s)")


if __name__ == "__main__":
    main()
