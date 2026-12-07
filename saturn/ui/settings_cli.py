"""``saturn --export-settings`` / ``--import-settings`` : réglages en fichier, pour les dotfiles."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, TextIO

from gi.repository import Gio, GLib

from saturn import BUS_NAME, INTERFACE, OBJECT_PATH

MAX_BYTES = 1_000_000


def _call(connection: Gio.DBusConnection, method: str, args: GLib.Variant | None) -> Any:
    reply = connection.call_sync(BUS_NAME, OBJECT_PATH, INTERFACE, method, args, None,
                                 Gio.DBusCallFlags.NONE, 60000, None)
    return reply.unpack()[0]


def _error(exc: GLib.Error) -> str:
    return Gio.DBusError.strip_remote_error(exc) or exc.message


def export_settings(connection: Gio.DBusConnection, target: str, out: TextIO = sys.stdout) -> int:
    try:
        text = _call(connection, "ExportSettings", None)
    except GLib.Error as exc:
        print(f"Export impossible : {_error(exc)}", file=sys.stderr)
        return 1
    if target == "-":
        out.write(text)
        return 0
    try:
        Path(target).expanduser().write_text(text, encoding="utf-8")
    except OSError as exc:
        print(f"Export impossible : {exc.strerror}", file=sys.stderr)
        return 1
    print(f"Réglages exportés dans {target}", file=out)
    return 0


def describe(summary: dict[str, Any]) -> list[str]:
    lines = []
    if summary["enable"]:
        lines.append("  activées : " + ", ".join(summary["enable"]))
    if summary["disable"]:
        lines.append("  désactivées : " + ", ".join(summary["disable"]))
    if summary["settings"]:
        lines.append(f"  réglages modifiés : {summary['settings']}")
    lines += [f"  ignoré : {item}" for item in summary["skipped"]]
    return lines


def import_settings(connection: Gio.DBusConnection, source: str, *, yes: bool, out: TextIO = sys.stdout,
                    ask: Any = input, interactive: bool | None = None) -> int:
    """Montre d'abord ce qui changera ; applique avec ``--yes`` ou après confirmation."""
    try:
        handle = sys.stdin.buffer if source == "-" else open(Path(source).expanduser(), "rb")
        with handle:
            text = handle.read(MAX_BYTES + 1).decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"Fichier illisible : {getattr(exc, 'strerror', None) or exc}", file=sys.stderr)
        return 1
    try:
        preview = _call(connection, "ImportSettings", GLib.Variant("(sb)", (text, False)))
    except GLib.Error as exc:
        print(f"Import impossible : {_error(exc)}", file=sys.stderr)
        return 1
    print(f"{preview['changes']} changement(s)", file=out)
    for line in describe(preview):
        print(line, file=out)
    if not preview["changes"]:
        return 0
    if not yes:
        if interactive is None:
            interactive = sys.stdin.isatty() and source != "-"
        if not interactive:
            print("Rien n'est appliqué sans --yes.", file=out)
            return 2
        if ask("Appliquer ? [o/N] ").strip().lower() not in ("o", "oui", "y", "yes"):
            print("Annulé.", file=out)
            return 2
    try:
        done = _call(connection, "ImportSettings", GLib.Variant("(sb)", (text, True)))
    except GLib.Error as exc:
        print(f"Import impossible : {_error(exc)}", file=sys.stderr)
        return 1
    print(f"{done['changes']} changement(s) appliqué(s)", file=out)
    return 0
