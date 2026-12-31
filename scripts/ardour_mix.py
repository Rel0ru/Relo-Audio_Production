#!/usr/bin/env python3
"""Mix stems in Ardour without a screen: one track per WAV, with gains and LV2 effects, exported to WAV.

Install Ardour first: bash scripts/get_plugins.sh ardour

  python3 scripts/ardour_mix.py stems/*.wav --out output/mix.wav
  python3 scripts/ardour_mix.py stems/*.wav --settings mix.json --session output/session
  python3 scripts/ardour_mix.py --plugins calf          # effects whose name contains a word
  python3 scripts/ardour_mix.py --controls "Calf Reverb"  # an effect's controls and their ranges

mix.json, keyed by file name without .wav, plus "Master":
  {"Lead": {"gain": -3, "fx": [{"plugin": "Calf Reverb", "Decay time": 2.5}]},
   "Master": {"fx": [{"plugin": "Calf Compressor", "Ratio": 2}]}}
"""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import soundfile as sf

TICKS = 282240000  # Ardour's time unit: ticks per second
START = 'AudioEngine:set_backend("None (Dummy)", "", "")\n'
FIND = """
local function find(name)
  for p in ARDOUR.LuaAPI.list_plugins():iter() do
    if p.type == ARDOUR.PluginType.LV2 and p.name == name then return p.unique_id end
  end
  error("no LV2 plugin called " .. name)
end
local function controls(proc, fn)
  local plug, n = proc:to_insert():plugin(0), 0
  for i = 0, plug:parameter_count() - 1 do
    if plug:parameter_is_control(i) then
      if plug:parameter_is_input(i) then fn(n, plug:parameter_label(i), plug, i) end
      n = n + 1
    end
  end
end
"""


def lua(code):
    env = {k: v for k, v in os.environ.items() if k != "DISPLAY"}
    with tempfile.NamedTemporaryFile("w", suffix=".lua") as f:
        f.write(START + FIND + code)
        f.flush()
        run = subprocess.run(["ardour8-lua", "-X", f.name], capture_output=True, text=True, env=env, timeout=300)
    lines = (run.stdout + run.stderr).splitlines()
    problems = [l for l in lines if l.startswith("Error:") or "lua error" in l.lower()]
    if problems:
        raise SystemExit("\n".join(problems))
    return [l[2:] for l in lines if l.startswith("> ")]


def q(text):
    return json.dumps(str(text), ensure_ascii=False)


def build(folder, stems, settings, rate):
    code = [f'local s = create_session({q(folder)}, {q(folder.name)}, {rate})', 'assert(s, "could not create the session")']
    for name in stems:
        code.append(f"s:new_audio_track(2, 2, nil, 1, {q(name)}, ARDOUR.PresentationInfo.max_order, ARDOUR.TrackMode.Normal, true)")
    for name, track in settings.items():
        code.append(f"do local r = s:route_by_name({q(name)}); assert(not r:isnil(), {q('no track called ' + name)})")
        code.append(f"r:gain_control():set_value({10 ** (track.get('gain', 0) / 20)}, PBD.GroupControlDisposition.NoGroup)")
        for fx in track.get("fx", []):
            code.append(f'do local p = ARDOUR.LuaAPI.new_plugin(s, find({q(fx["plugin"])}), ARDOUR.PluginType.LV2, "")')
            code.append("r:add_processor_by_index(p, -1, nil, true)")
            for label, value in fx.items():
                if label != "plugin":
                    code.append(f"do local hit = false; controls(p, function(n, l) if l == {q(label)} then "
                                f"hit = ARDOUR.LuaAPI.set_processor_param(p, n, {float(value)}) end end); "
                                f"assert(hit, {q(fx['plugin'] + ' has no control called ' + label)}) end")
            code.append("end")
        code.append("end")
    code += ['s:save_state("")', "close_session()", 'print("> ok")']
    if lua("\n".join(code)) != ["ok"]:
        raise SystemExit("Ardour did not finish building the session")


def place(folder, stems):
    """Ardour's scripting has no import call without its window, so the audio is written into the session file."""
    path = folder / f"{folder.name}.ardour"
    tree = ET.parse(path)
    root = tree.getroot()
    counter, longest = int(root.get("id-counter")), 0

    def new_id():
        nonlocal counter
        counter += 1
        return str(counter)

    audio = folder / "interchange" / folder.name / "audiofiles"  # any other folder name makes Ardour stop and ask
    audio.mkdir(parents=True, exist_ok=True)
    for playlist in root.find("Playlists"):
        name = playlist.get("name")
        data, rate = sf.read(stems[name], dtype="float32", always_2d=True)
        length = len(data) * (TICKS // rate)
        longest = max(longest, length)
        region = {"name": f"{name}.1", "muted": "0", "opaque": "1", "locked": "0", "automatic": "0", "whole-file": "0", "import": "0",
                  "external": "0", "hidden": "0", "position-locked": "0", "start": "a0", "length": f"a{length}@a0", "sync-position": "a0",
                  "ancestral-start": "a0", "ancestral-length": f"a{length}@a0", "stretch": "1", "shift": "1", "layering-index": "0",
                  "id": new_id(), "type": "audio", "first-edit": "nothing", "channels": "2", "scale-amplitude": "1", "envelope-active": "0",
                  "default-fade-in": "1", "default-fade-out": "1", "fade-in-active": "1", "fade-out-active": "1"}
        for c, side in enumerate("LR"):
            file, source = f"{name}%{side}.wav", new_id()
            sf.write(audio / file, data[:, min(c, data.shape[1] - 1)], rate, subtype="FLOAT")
            ET.SubElement(root.find("Sources"), "Source", {"name": file, "take-id": "", "type": "audio", "flags": "", "id": source,
                                                           "channel": "0", "origin": "", "gain": "1"})
            region[f"source-{c}"] = region[f"master-source-{c}"] = source
        ET.SubElement(playlist, "Region", region)
    ET.SubElement(root.find("Locations"), "Location", {"id": new_id(), "name": "session", "start": "a0", "end": f"a{longest}",
                                                       "flags": "IsSessionRange", "locked": "0"})
    root.set("id-counter", str(counter + 1))
    tree.write(path, encoding="UTF-8", xml_declaration=True)


def export(folder, out, seconds, tmp):
    """Ubuntu's Ardour 8.4 is unreliable here: exports sometimes stall, crash once the file is written, start 16 samples
    late, or (about 1 in 20) come out wrong while looking normal. So export until two results agree."""
    done = []
    for attempt in range(8):
        file = tmp / f"take{attempt}.wav"
        try:
            subprocess.run(["ardour8-export", "-b", "24", "-o", str(file), str(folder), folder.name],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=30 + seconds / 2)
        except subprocess.TimeoutExpired:
            continue
        if not file.exists() or abs(sf.info(file).duration - seconds) > 0.1:
            continue
        audio = sf.read(file, dtype="float32", always_2d=True)[0]
        for other_file, other in done:
            for shift in (0, 16, -16):
                a, b = audio[max(shift, 0):], other[max(-shift, 0):]
                n = min(len(a), len(b))
                if np.sqrt(np.mean((a[:n] - b[:n]) ** 2)) < 1e-4:
                    shutil.copy(other_file, out)
                    return
        done.append((file, audio))
    raise SystemExit("Ardour gave no two matching exports in 8 tries")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stems", nargs="*", type=Path)
    ap.add_argument("--settings", type=Path)
    ap.add_argument("--out", type=Path, default=Path("output/ardour_mix.wav"))
    ap.add_argument("--session", type=Path, help="keep the Ardour session in this new folder")
    ap.add_argument("--plugins", metavar="WORD")
    ap.add_argument("--controls", metavar="PLUGIN")
    args = ap.parse_args()
    if not shutil.which("ardour8-lua"):
        raise SystemExit("Ardour is not installed. Run: bash scripts/get_plugins.sh ardour")
    with tempfile.TemporaryDirectory() as tmp:
        if args.plugins is not None:
            names = lua(f'create_session({q(tmp + "/x")}, "x", 48000)\n'
                        'for p in ARDOUR.LuaAPI.list_plugins():iter() do if p.type == ARDOUR.PluginType.LV2 then print("> " .. p.name) end end\n'
                        'close_session()')
            print("\n".join(sorted(n for n in names if args.plugins.lower() in n.lower())))
            return
        if args.controls:
            print("\n".join(lua(f'''local s = create_session({q(tmp + "/x")}, "x", 48000)
local p = ARDOUR.LuaAPI.new_plugin(s, find({q(args.controls)}), ARDOUR.PluginType.LV2, "")
controls(p, function(n, l, plug, i) local _, d = plug:get_parameter_descriptor(i, ARDOUR.ParameterDescriptor())
  print(string.format("> %s: %g to %g, starts at %g", l, d[2].lower, d[2].upper, d[2].normal)) end)
close_session()''')))
            return
        if not args.stems:
            ap.error("give at least one WAV file")
        stems = {p.stem: p for p in args.stems}
        rates = {sf.info(p).samplerate for p in args.stems}
        if len(rates) > 1 or len(stems) < len(args.stems) or "Master" in stems:
            raise SystemExit("Stems need one shared sample rate and distinct names, none of them Master")
        folder = args.session.resolve() if args.session else Path(tmp) / "session"
        if folder.exists():
            raise SystemExit(f"{folder} already exists")
        folder.parent.mkdir(parents=True, exist_ok=True)
        build(folder, stems, json.loads(args.settings.read_text()) if args.settings else {}, rates.pop())
        place(folder, stems)
        out = args.out.resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        export(folder, out, max(sf.info(p).duration for p in args.stems), Path(tmp))
        info = sf.info(out)
        print(f"Wrote {args.out}: {len(stems)} tracks, {info.duration:.1f} s, {info.samplerate} Hz, 24-bit")


if __name__ == "__main__":
    main()
