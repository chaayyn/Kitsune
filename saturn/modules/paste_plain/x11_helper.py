"""Processus à part qui possède la sélection X11 CLIPBOARD, avec plusieurs formats.

Gtk 3 sait offrir autant de formats qu'on veut ; c'est ce qui permet de remettre
un presse-papiers « riche » (texte + HTML + …) à l'identique. Sous GNOME Wayland,
XWayland relaie cette sélection vers les applis Wayland.

* ``own`` : lit les formats sur l'entrée standard (JSON, valeurs en base64) et
  les offre jusqu'à ce qu'une autre appli copie quelque chose.
* ``paste`` (X11) : met le texte brut, envoie Ctrl+V, puis remet l'original.

Le résultat est une ligne JSON sur la sortie standard, refermée aussitôt.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

#: Cibles gérées par le protocole lui-même : elles n'ont pas de contenu à garder.
PROTOCOL_TARGETS = {"TARGETS", "TIMESTAMP", "MULTIPLE", "SAVE_TARGETS", "DELETE", "INSERT_SELECTION", "INSERT_PROPERTY"}
TEXT_TARGETS = ("UTF8_STRING", "text/plain;charset=utf-8", "text/plain", "STRING", "TEXT")
MAX_BYTES = 25 * 1024 * 1024


def report(**result) -> None:
    """Une seule ligne, puis on rend la main à l'appelant (le processus reste en vie)."""
    print(json.dumps(result), flush=True)
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    os.close(devnull)


class Owner:
    def __init__(self) -> None:
        self.widget = Gtk.Invisible()
        self.widget.realize()
        self.selection = Gdk.SELECTION_CLIPBOARD
        self.data: dict[str, bytes] = {}
        self.served = 0
        self.lost = False
        self.widget.connect("selection-get", self._on_get)
        self.widget.connect("selection-clear-event", self._on_clear)

    def own(self, data: dict[str, bytes]) -> bool:
        self.data, self.served, self.lost = data, 0, False
        Gtk.selection_clear_targets(self.widget, self.selection)
        for target in data:
            Gtk.selection_add_target(self.widget, self.selection, Gdk.Atom.intern(target, False), 0)
        return Gtk.selection_owner_set(self.widget, self.selection, Gdk.CURRENT_TIME)

    def _on_get(self, _widget, selection_data, _info, _time) -> None:
        target = selection_data.get_target()
        payload = self.data.get(target.name())
        if payload is not None:
            self.served += 1
            selection_data.set(target, 8, payload)

    def _on_clear(self, _widget, _event) -> bool:
        self.lost = True
        return False


def pump(seconds: float, until=lambda: False) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not until():
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


def read_all(clipboard) -> dict[str, bytes]:
    ok, atoms = clipboard.wait_for_targets()
    data: dict[str, bytes] = {}
    for atom in atoms if ok else []:
        name = atom.name()
        if name in PROTOCOL_TARGETS:
            continue
        contents = clipboard.wait_for_contents(atom)
        raw = contents.get_data() if contents is not None else None
        if raw is not None and len(raw) <= MAX_BYTES:
            data[name] = bytes(raw)
    return data


def serve_until_lost(owner: Owner) -> None:
    GLib.timeout_add(200, lambda: not owner.lost or (Gtk.main_quit() or False))
    Gtk.main()


def mode_own() -> int:
    data = {name: base64.b64decode(value) for name, value in json.load(sys.stdin).items()}
    owner = Owner()
    if not owner.own(data):
        report(status="error", message="Sélection X11 refusée")
        return 1
    pump(0.05)
    report(status="ok")
    serve_until_lost(owner)
    return 0


def active_class() -> str:
    try:
        return subprocess.run(
            ["xdotool", "getactivewindow", "getwindowclassname"], capture_output=True, text=True, timeout=2,
        ).stdout.strip().lower()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def mode_paste(delay: float, terminals: list[str], text: str | None = None) -> int:
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    given = text is not None
    if not given:
        text = clipboard.wait_for_text()
    if not text:
        report(status="empty", message="Aucun texte à coller")
        return 0
    original = read_all(clipboard)
    payload = text.encode()
    owner = Owner()
    owner.own({target: payload for target in TEXT_TARGETS})
    pump(0.05)
    combo = "ctrl+shift+v" if any(t and t in active_class() for t in terminals) else "ctrl+v"
    sent = subprocess.run(["xdotool", "key", "--clearmodifiers", combo], stderr=subprocess.DEVNULL).returncode == 0
    pump(delay)
    if owner.lost:
        # Une autre appli a copié entre-temps : on ne lui écrase pas sa copie.
        report(status="ok" if sent else "error", restored=False, message="")
        return 0
    if given and not original:
        # Le presse-papiers était vide : rien à remettre, l'extrait y reste.
        report(status="ok" if sent else "error", restored=True, message="" if sent else "xdotool a échoué")
        serve_until_lost(owner)
        return 0
    restored = owner.own(original)
    pump(0.05)
    report(status="ok" if sent else "error", restored=restored, message="" if sent else "xdotool a échoué")
    serve_until_lost(owner)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("own", "paste"))
    parser.add_argument("--delay", type=float, default=0.5)
    parser.add_argument("--terminal", action="append", default=[])
    parser.add_argument("--stdin", action="store_true", help="coller le texte lu sur l'entrée standard")
    args = parser.parse_args()
    if not Gtk.init_check(None)[0]:
        report(status="error", message="Aucun affichage X11")
        return 1
    if args.mode == "own":
        return mode_own()
    text = sys.stdin.buffer.read().decode() if args.stdin else None
    return mode_paste(args.delay, [t.lower() for t in args.terminal], text)


if __name__ == "__main__":
    raise SystemExit(main())
