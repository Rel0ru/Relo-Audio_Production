"""Load Surge XT presets into pedalboard. Surge's VST3 has no preset loader of its own that a script can call,
so this swaps the preset's data into the plugin's saved state."""
import os
import re
import struct
from pathlib import Path

import numpy as np
import pedalboard

SURGE = Path(os.environ.get("SURGE_HOME", "/opt/surge"))
PLUGIN = SURGE / "lib/vst3/Surge XT.vst3"
PRESETS = SURGE / "share/surge-xt"
ALPHABET = ".ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+"  # JUCE's own base64 variant


def _encode(data):
    bits = np.unpackbits(np.frombuffer(data, np.uint8), bitorder="little")
    bits = np.append(bits, np.zeros(-len(bits) % 6, np.uint8)).reshape(-1, 6)
    return f"{len(data)}." + "".join(ALPHABET[i] for i in bits @ (1, 2, 4, 8, 16, 32))


def preset_path(name):
    """'Leads/Butter' (factory) or any path under patches_factory / patches_3rdparty, without .fxp."""
    for root in ("patches_factory", "patches_3rdparty"):
        path = PRESETS / root / f"{name}.fxp"
        if path.is_file():
            return path
    raise FileNotFoundError(f"No Surge XT preset called {name!r}. List them with: python3 scripts/surge.py [search]")


def load(name=None):
    plugin = pedalboard.load_plugin(str(PLUGIN))
    if name is None:
        return plugin
    chunk = preset_path(name).read_bytes()[60:]  # skip the .fxp header
    raw = plugin.raw_state
    start = raw.index(b"<?xml")
    xml = raw[start:].rstrip(b"\0").decode()
    xml = re.sub(r"<IComponent>.*?</IComponent>", lambda _: f"<IComponent>{_encode(chunk)}</IComponent>", xml, flags=re.S)
    xml = re.sub(r"<IEditController>.*?</IEditController>", "", xml, flags=re.S)
    body = xml.encode() + b"\0"
    plugin.raw_state = raw[:4] + struct.pack("<I", len(body) - 1) + body
    return plugin


if __name__ == "__main__":
    import sys

    word = " ".join(sys.argv[1:]).lower()
    for root in ("patches_factory", "patches_3rdparty"):
        for path in sorted((PRESETS / root).rglob("*.fxp")):
            name = str(path.relative_to(PRESETS / root))[:-4]
            if word in name.lower():
                print(name)
