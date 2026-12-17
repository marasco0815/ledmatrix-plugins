#!/usr/bin/env python3
"""spotify_allowed_devices: only the named Spotify devices reach the panel.

A car's Spotify integration can keep reporting "playing" after the car shuts
off, so a paused song held the panel through live priority for hours. With
the setting, playback on any device not listed counts as nothing playing.
Empty keeps the old behaviour: every device shows.

The two helpers are lifted out of manager.py and run on a stand-in object, so
this needs no core checkout, spotipy or socketio.

Run: python3 plugins/ledmatrix-music/test_spotify_allowed_devices.py
"""

import ast
import json
import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
SRC = (PLUGIN_DIR / "manager.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)
FUNCS = {n.name: n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef)}

results = []


def check(name, ok):
    results.append((name, bool(ok)))
    print(f"  [{'pass' if ok else 'FAIL'}] {name}")


class _Log:
    def __init__(self):
        self.infos = []

    def info(self, msg, *args):
        self.infos.append(msg % args if args else msg)


def _stand_in():
    """A bare object carrying the two helpers, as MusicPlugin defines them."""
    ns = {}
    for name in ("_normalise_device_names", "_spotify_device_allowed"):
        exec(compile(ast.Module(body=[FUNCS[name]], type_ignores=[]),
                     "manager.py", "exec"), ns)

    class StandIn:
        _normalise_device_names = staticmethod(ns["_normalise_device_names"])
        _spotify_device_allowed = ns["_spotify_device_allowed"]

        def __init__(self, allowed):
            self.logger = _Log()
            self.spotify_allowed_devices = self._normalise_device_names(allowed)

    return StandIn


def playing_on(name):
    return {"is_playing": True, "item": {"name": "A song"},
            "device": {"name": name, "type": "AVR"}}


def main():
    StandIn = _stand_in()

    # Normalising the setting.
    norm = StandIn._normalise_device_names
    check("names are matched case-insensitively and trimmed",
          norm([" Denon AVR-X6500H "]) == frozenset({"denon avr-x6500h"}))
    check("a lone string counts as one name", norm("Basement") == frozenset({"basement"}))
    check("blanks and None are dropped", norm(["", "  ", None]) == frozenset())
    check("anything else reads as empty", norm(42) == frozenset() and norm(None) == frozenset())

    # Empty setting: every device shows, as before 1.6.0.
    p = StandIn([])
    check("empty: a car still counts", p._spotify_device_allowed(playing_on("BMW 12345")))
    check("empty: playback with no device info still counts", p._spotify_device_allowed({"is_playing": True}))

    # Only the Denon.
    p = StandIn(["Denon AVR-X6500H"])
    check("the listed device shows", p._spotify_device_allowed(playing_on("Denon AVR-X6500H")))
    check("matching ignores case", p._spotify_device_allowed(playing_on("DENON avr-x6500h")))
    check("a car does not", not p._spotify_device_allowed(playing_on("BMW 12345")))
    check("a phone does not", not p._spotify_device_allowed(playing_on("Mark's iPhone")))
    check("no device info does not", not p._spotify_device_allowed({"is_playing": True}))
    check("a name that only contains the listed one does not",
          not p._spotify_device_allowed(playing_on("Denon AVR-X6500H Zone 2")))

    # Logging: once per ignored device, not every 2-second poll.
    p = StandIn(["Denon AVR-X6500H"])
    for _ in range(5):
        p._spotify_device_allowed(playing_on("BMW 12345"))
    check("an ignored device is logged once, not every poll", len(p.logger.infos) == 1)
    p._spotify_device_allowed(playing_on("Denon AVR-X6500H"))
    p._spotify_device_allowed(playing_on("BMW 12345"))
    check("it is logged again after the allowed device played", len(p.logger.infos) == 2)

    # Wiring in manager.py.
    poll = ast.unparse(FUNCS["_poll_music_data"])
    check("the Spotify poll gates on the device", "self._spotify_device_allowed(spotify_track)" in poll)
    load = ast.unparse(FUNCS["_load_config"])
    check("_load_config reads the setting with a [] default",
          "self.config.get('spotify_allowed_devices', [])" in load)
    init = ast.unparse(FUNCS["__init__"])
    check("__init__ starts with no filter", "self.spotify_allowed_devices = frozenset()" in init)

    # Schema matches.
    schema = json.loads((PLUGIN_DIR / "config_schema.json").read_text(encoding="utf-8"))
    prop = schema["properties"].get("spotify_allowed_devices", {})
    check("schema: an array of strings defaulting to []",
          prop.get("type") == "array" and prop.get("items", {}).get("type") == "string"
          and prop.get("default") == [])

    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
