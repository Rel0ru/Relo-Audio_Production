#!/usr/bin/env python3
"""Load the plugins from get_plugins.sh into pedalboard, with their factory presets.

  python3 scripts/plugins.py                 # list the plugins
  python3 scripts/plugins.py odin2 brass     # list a synth's presets that contain a word
  python3 scripts/plugins.py lsp stereo      # list the effects inside the LSP bundle
  python3 scripts/plugins.py --test          # load every plugin and put sound through it

In Python: plugins.load("odin2", "Leads/Synth Brass"), plugins.load("lsp", "Compressor Stereo").
"""
import os
import re
import struct
import sys
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
import pedalboard
from mido import Message

sys.path.insert(0, str(Path(__file__).parent))
from surge import ALPHABET, _encode

HOME = Path(os.environ.get("PLUGIN_HOME", "/opt/plugins"))
FILES = {"odin2": "Odin2", "ob-xf": "OB-Xf", "firefly": "FireflySynth2", "dexed": "Dexed", "chowkick": "ChowKick",
         "chowtape": "CHOWTapeModel", "fire": "Fire", "vitalreverb": "VitalReverb", "lsp": "lsp-plugins"}
CARTRIDGES = Path.home() / ".local/share/DigitalSuburban/Dexed/Cartridges"  # Dexed unpacks its own sounds here


def _decode(text):
    size, body = text.split(".", 1)
    codes = np.array([ALPHABET.index(c) for c in body], np.uint8)
    return np.packbits((codes[:, None] >> np.arange(6) & 1).ravel(), bitorder="little").tobytes()[:int(size)]


def _get_state(plugin):
    return _decode(re.search(rb"<IComponent>(.*?)</IComponent>", plugin.raw_state, re.S).group(1).decode())


def _set_state(plugin, chunk):
    raw = plugin.raw_state
    xml = raw[raw.index(b"<?xml"):].rstrip(b"\0").decode()
    xml = re.sub(r"<IComponent>.*?</IComponent>", lambda _: f"<IComponent>{_encode(chunk)}</IComponent>", xml, flags=re.S)
    xml = re.sub(r"<IEditController>.*?</IEditController>", "", xml, flags=re.S).encode() + b"\0"
    plugin.raw_state = raw[:4] + struct.pack("<I", len(xml) - 1) + xml


def _xml_chunk(xml):
    data = xml.encode()
    return b"VC2!" + struct.pack("<I", len(data)) + data + b"\0"


def _value_tree(data):
    """Odin 2 presets are JUCE's binary tree format; its saved state is the same tree as XML."""
    at = 0

    def text():
        nonlocal at
        end = data.index(b"\0", at)
        out, at = data[at:end].decode(), end + 1
        return out

    def number():
        nonlocal at
        size = data[at] & 127
        out = int.from_bytes(data[at + 1:at + 1 + size], "little")
        at += 1 + size
        return out

    def value():
        nonlocal at
        size = number()
        raw, at = data[at:at + size], at + size
        if not raw:
            return ""
        kind, raw = raw[0], raw[1:]
        if kind in (1, 4, 6):
            return str(struct.unpack({1: "<i", 4: "<d", 6: "<q"}[kind], raw)[0])
        return {2: "1", 3: "0"}.get(kind) or raw.rstrip(b"\0").decode()

    def node():
        name = text()
        attrs = "".join(f" {text()}={quoteattr(value())}" for _ in range(number()))
        return f"<{name}{attrs}>" + "".join(node() for _ in range(number())) + f"</{name}>"

    return node()


def _voices(cartridge):
    data = cartridge.read_bytes()
    return [data[6 + i * 128 + 118:6 + i * 128 + 128].decode("ascii", "replace").strip() for i in range(32)]


def _unpack_voice(b):
    """A DX7 cartridge packs each sound into 128 bytes; Dexed plays the 155-byte unpacked form."""
    out = []
    for op in range(0, 102, 17):
        o = b[op:op + 17]
        out += [*o[:11], o[11] & 3, o[11] >> 2 & 3, o[12] & 7, o[13] & 3, o[13] >> 2 & 7, o[14], o[15] & 1, o[15] >> 1 & 31, o[16], o[12] >> 3 & 15]
    out += [*b[102:110], b[110] & 31, b[111] & 7, b[111] >> 3 & 1, *b[112:116], b[116] & 1, b[116] >> 1 & 7, b[116] >> 4 & 7, *b[117:128]]
    return bytes(out)


def presets(name):
    if name in ("odin2", "ob-xf"):
        root = HOME / "presets" / name
        return sorted(str(p.relative_to(root).with_suffix("")) for p in root.rglob("*") if p.suffix in (".odin", ".fxp"))
    if name == "lsp":
        return sorted(pedalboard.VST3Plugin.get_plugin_names_for_file(str(HOME / "lsp-plugins.vst3")))
    if name == "dexed":
        if not CARTRIDGES.exists():
            load(name)
        return [f"{c.relative_to(CARTRIDGES).with_suffix('')}/{v}" for c in sorted(CARTRIDGES.rglob("*.syx")) for v in _voices(c)]
    if name == "chowkick":
        return list(load(name).parameters["program"].valid_values)
    return []


def load(name, preset=None):
    path = str(HOME / f"{FILES[name]}.vst3")
    if name == "lsp":
        return pedalboard.load_plugin(path, plugin_name=preset or "Compressor Stereo")
    plugin = pedalboard.load_plugin(path)
    if preset is None:
        return plugin
    if preset not in presets(name):
        raise ValueError(f"{name} has no preset {preset!r}. List them with: python3 scripts/plugins.py {name}")
    if name == "odin2":
        tree = _value_tree((HOME / "presets/odin2" / f"{preset}.odin").read_bytes())
        _set_state(plugin, _xml_chunk(f'<?xml version="1.0" encoding="UTF-8"?> {tree}'))
    elif name == "ob-xf":
        xml = (HOME / "presets/ob-xf" / f"{preset}.fxp").read_bytes()[68:].rstrip(b"\0").decode()
        attrs = re.search(r"<OB-Xf(.*?)/?>", xml, re.S).group(1)
        version = re.search(r'ob-xf_version="[^"]*"', attrs).group(0)
        _set_state(plugin, _xml_chunk(f'<?xml version="1.0" encoding="UTF-8"?> <OB-Xf {version} single-program-format="1">'
                                      f'<program{attrs.replace(version, "")}/></OB-Xf>'))
    elif name == "dexed":
        cartridge, voice = preset.rsplit("/", 1)
        file = CARTRIDGES / f"{cartridge}.syx"
        data, index = file.read_bytes(), _voices(file).index(voice)
        state = _get_state(plugin)[8:].rstrip(b"\0").decode()
        current = _decode(re.search(r'program="([^"]*)"', state).group(1))
        voice = _unpack_voice(data[6 + index * 128:134 + index * 128]) + current[155:]
        for key, value in (("sysex", _encode(data)), ("program", _encode(voice)), ("currentProgram", str(index))):
            state = re.sub(rf'\b{key}="[^"]*"', lambda _: f'{key}="{value}"', state)
        _set_state(plugin, _xml_chunk(state))
    elif name == "chowkick":
        plugin.program = preset
        for _ in range(3):  # the change lands a few blocks later, and a reset would undo it
            plugin([], duration=0.1, sample_rate=44100, num_channels=2, reset=False)
        plugin.raw_state = plugin.raw_state
    return plugin


def test():
    rng = np.random.default_rng(0)
    noise = (rng.normal(0, 0.1, (2, 88200)) * np.exp(-np.arange(88200) % 22050 / 4000)).astype("float32")
    notes = [Message("note_on", note=50, velocity=100, time=0.1), Message("note_off", note=50, velocity=0, time=1.0)]
    settings = {"chowtape": None, "fire": None, "vitalreverb": None, "lsp": "Compressor Stereo"}
    bad = 0
    for name in FILES:
        try:
            plugin = load(name, settings.get(name))
            if plugin.is_instrument:
                level = np.sqrt((plugin(notes, duration=1.5, sample_rate=44100, num_channels=2) ** 2).mean())
            else:
                level = np.sqrt(((plugin(noise, 44100)[:, :88200] - noise) ** 2).mean())
            ok = np.isfinite(level) and level > 1e-4
        except Exception as error:
            ok, level = False, 0
            print(f"  {error}")
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'}: {name}", flush=True)
    return bad


if __name__ == "__main__":
    if "--test" in sys.argv:
        sys.exit(test())
    if len(sys.argv) < 2:
        print("\n".join(f"{k:12} {v}" for k, v in FILES.items()))
    else:
        word = " ".join(sys.argv[2:]).lower()
        print("\n".join(p for p in presets(sys.argv[1]) if word in p.lower()))
