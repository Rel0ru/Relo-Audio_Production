#!/usr/bin/env python3
"""Turn the note data Suno's listener returns into one MIDI file on a bar grid.

Ask the Suno connector's audio-listen tool, one stretch at a time (15 s works well):
  "Return the raw MIDI transcription as JSON for 0 s to 15 s, every track including drums, every note."
Save each answer to its own file, then:
  python3 scripts/suno_notes_to_midi.py answers/*.txt --out song.mid [--name "My song"] [--bpm 128.7]
"""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import mido
import numpy as np

PROGRAM = {"Bass": 38, "Pads": 89, "Lead": 81, "Vocal chops": 54}


def notes_from(path):
    text = path.read_text()
    try:
        text = json.loads(text).get("answer", text)  # a saved audio-listen result
    except (json.JSONDecodeError, AttributeError):
        pass
    block = re.search(r"```json\s*(.*?)```", text, re.S)
    data = json.loads(block.group(1) if block else text)
    if data.get("truncated"):
        print(f"{path}: Suno cut this answer short, so notes are missing. Ask for a shorter stretch.")
    for track in data["tracks"]:
        for n in track.get("notes", []):
            yield track["name"], n["pitch"], n["start_s"], n["end_s"], n["velocity"]


def fit(notes, bpm):
    """Tempo and the time of bar 1, from where notes start and where the bass changes pitch."""
    on = np.array([n[2] for n in notes])
    hit = lambda b: abs(np.exp(-2j * np.pi * on * b / 15).sum()) / len(on)
    if not bpm:
        coarse = max(np.arange(70, 180, 0.02), key=hit)
        bpm = max(np.arange(coarse - 0.05, coarse + 0.05, 0.002), key=hit)
    step = 15 / bpm
    phase = np.angle(np.exp(2j * np.pi * on / step).sum()) / (2 * np.pi) * step
    bass = sorted((n[2], n[1]) for n in notes if n[0] == "bass")
    votes = np.zeros(16)
    for (_, a), (t, b) in zip(bass, bass[1:]):
        votes[round((t - phase) / step) % 16] += a % 12 != b % 12
    start = phase + int(votes.argmax()) * step
    while start - 16 * step > -0.05:
        start -= 16 * step
    return float(bpm), start, step, hit(bpm)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("answers", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--bpm", type=float, help="set this if the tempo comes out wrong")
    args = ap.parse_args()

    notes = sorted({(t, p, s): (t, p, s, e, v) for f in args.answers for t, p, s, e, v in notes_from(f)}.values(), key=lambda n: n[2])
    bpm, start, step, score = fit(notes, args.bpm)
    parts = defaultdict(list)
    for t, p, s, e, v in notes:
        part = {"drums": "Drums", "bass": "Bass", "vocals": "Vocal chops"}.get(t) or ("Pads" if e - s > 0.9 else "Lead")
        at = max(0, (s - start) / step)
        at = round(at) if abs(at - round(at)) < 0.22 else at  # snap to 16ths, keep real off-grid hits
        parts[part].append([round(at * 120), round((at + max((e - s) / step, 0.4)) * 120), p, v])

    midi = mido.MidiFile(ticks_per_beat=480)
    head = mido.MidiTrack([mido.MetaMessage("track_name", name=args.name or args.out.stem), mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm)),
                           mido.MetaMessage("time_signature", numerator=4, denominator=4)])
    midi.tracks.append(head)
    for i, part in enumerate(p for p in ("Bass", "Pads", "Lead", "Vocal chops", "Drums") if p in parts):
        channel = 9 if part == "Drums" else i
        track = mido.MidiTrack([mido.MetaMessage("track_name", name=part)])
        if channel != 9:
            track.append(mido.Message("program_change", program=PROGRAM[part], channel=channel))
        by_pitch, events, now = defaultdict(list), [], 0
        for n in sorted(parts[part]):
            by_pitch[n[2]].append(n)
        for row in by_pitch.values():
            for a, b in zip(row, row[1:] + [None]):
                off = min(a[1], b[0]) if b else a[1]  # a repeated note ends before it starts again
                if off > a[0]:
                    events += [(a[0], 1, a[2], a[3]), (off, 0, a[2], 0)]
        for tick, on, pitch, vel in sorted(events):
            track.append(mido.Message("note_on" if on else "note_off", note=pitch, velocity=vel, channel=channel, time=tick - now))
            now = tick
        midi.tracks.append(track)
        print(f"{part}: {len(parts[part])} notes")
    midi.save(args.out)
    print(f"Wrote {args.out}: {bpm:.2f} BPM, bar 1 at {start:.2f} s, grid fit {score:.2f} (1 is perfect)")


if __name__ == "__main__":
    main()
