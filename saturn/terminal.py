"""Ouvrir un terminal sur une commande, pour ce qui demande ``sudo``.

Saturn n'élève jamais ses propres droits : l'utilisateur voit la commande, son résultat,
et donne lui-même son mot de passe.
"""

from __future__ import annotations

import shutil
import subprocess

#: (programme, arguments placés avant la commande).
TERMINALS = (
    ("ptyxis", ("--new-window", "--")), ("kgx", ("--",)), ("gnome-terminal", ("--",)), ("konsole", ("-e",)),
    ("xfce4-terminal", ("-x",)), ("kitty", ()), ("alacritty", ("-e",)), ("foot", ()), ("wezterm", ("start", "--")),
    ("tilix", ("-e",)), ("qterminal", ("-e",)), ("xdg-terminal-exec", ()), ("x-terminal-emulator", ("-e",)), ("xterm", ("-e",)),
)
#: « "$@" » : les arguments ne sont jamais interprétés par le shell.
SCRIPT = (
    'printf "\\033[1m%s\\033[0m\\n\\n" "$*"; "$@"; code=$?; '
    'printf "\\n%s" "Terminé (code $code). Entrée pour fermer."; read -r _; exit $code'
)


def find() -> tuple[str, tuple[str, ...]] | None:
    for name, before in TERMINALS:
        path = shutil.which(name)
        if path:
            return path, before
    return None


def command_line(command: list[str]) -> list[str] | None:
    found = find()
    if found is None:
        return None
    return [found[0], *found[1], "/bin/sh", "-c", SCRIPT, "saturn", *command]


def run(command: list[str]) -> bool:
    """``False`` si aucun terminal n'est installé."""
    line = command_line(command)
    if line is None:
        return False
    subprocess.Popen(line, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True
