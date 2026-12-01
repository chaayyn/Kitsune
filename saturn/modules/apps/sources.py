"""Lire ce qui est installé et ce qui peut être mis à jour. Rien ici ne change le système."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import shutil
from pathlib import Path
from typing import Any

TIMEOUT = 60.0
APT_LINE = re.compile(r"^([a-z0-9][a-z0-9+.-]+)/\S+ (\S+) \S+ \[upgradable from: (\S+?)\]")
REMOVED = re.compile(r"^Remv ([a-z0-9][a-z0-9+.-]+)")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+._:-]*$")


async def output(*args: str) -> str:
    """Sortie d'une commande de lecture, chaîne vide si elle manque ou échoue."""
    if shutil.which(args[0]) is None:
        return ""
    process = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        env={**os.environ, "LC_ALL": "C.UTF-8"})
    try:
        out, _ = await asyncio.wait_for(process.communicate(), TIMEOUT)
    except (TimeoutError, asyncio.CancelledError) as exc:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        return ""
    return out.decode(errors="replace")


# -- mises à jour ---------------------------------------------------------------------------


def parse_apt(text: str) -> list[dict[str, str]]:
    found = []
    for line in text.splitlines():
        match = APT_LINE.match(line)
        if match:
            found.append({"id": match[1], "name": match[1], "version": match[2], "current": match[3]})
    return found


def parse_columns(text: str, *names: str) -> list[dict[str, str]]:
    """Colonnes de ``flatpak`` séparées par des tabulations."""
    rows = []
    for line in text.splitlines():
        fields = [field.strip() for field in line.split("\t")]
        if len(fields) >= len(names) and NAME.match(fields[0]):
            rows.append(dict(zip(names, fields, strict=False)))
    return rows


async def apt_updates() -> list[dict[str, str]]:
    return parse_apt(await output("apt", "list", "--upgradable"))


async def apt_update_command() -> list[str]:
    """``upgrade`` ne retire jamais rien ; s'il ne peut rien faire (Kali, Debian sid…), il faut
    ``full-upgrade``, qui montre ce qu'il retirerait et attend une réponse."""
    text = await output("apt-get", "-s", "upgrade")
    return UPDATE["apt"] if re.search(r"^Inst ", text, re.MULTILINE) else ["sudo", "apt", "full-upgrade"]


async def flatpak_updates() -> list[dict[str, str]]:
    # --cached : la liste déjà connue, sans réseau.
    rows = parse_columns(await output("flatpak", "remote-ls", "--updates", "--cached", "--columns=application,name,version"),
                         "id", "name", "version")
    return [{**row, "current": ""} for row in rows]


def apt_lists_age(root: Path, now: float) -> float:
    """Secondes depuis la dernière actualisation des listes, -1 si inconnue."""
    for name in ("var/cache/apt/pkgcache.bin", "var/lib/apt/lists"):
        with contextlib.suppress(OSError):
            return max(0.0, now - (root / name).stat().st_mtime)
    return -1.0


# -- applications installées -----------------------------------------------------------------


def parse_dpkg_owners(text: str) -> dict[str, str]:
    """« paquet: /chemin » ; un chemin à plusieurs paquets n'a pas de propriétaire clair."""
    owners = {}
    for line in text.splitlines():
        package, _, path = line.partition(": ")
        if path.startswith("/") and "," not in package and " " not in package:
            owners[path] = package.split(":")[0]
    return owners


async def dpkg_owners(paths: list[str]) -> dict[str, str]:
    return parse_dpkg_owners(await output("dpkg", "-S", *paths)) if paths else {}


async def dpkg_details(packages: list[str]) -> dict[str, dict[str, Any]]:
    text = await output("dpkg-query", "-W", "-f", "${Package}\\t${Version}\\t${Installed-Size}\\t${Priority}\\t${Essential}\\n", *packages)
    found = {}
    for line in text.splitlines():
        fields = line.split("\t")
        if len(fields) == 5:
            size = int(fields[2]) * 1024 if fields[2].isdigit() else 0
            found[fields[0]] = {"version": fields[1], "size": size,
                                "protected": fields[4] == "yes" or fields[3] in {"required", "important"}}
    return found


async def apt_removal(package: str) -> list[str]:
    """Paquets que retirer celui-ci ferait disparaître (simulation, sans droits)."""
    text = await output("apt-get", "-s", "remove", "--", package)
    return [match[1] for match in map(REMOVED.match, text.splitlines()) if match]


def kind_of(path: str) -> tuple[str, str]:
    """(source, identifiant) d'après l'emplacement du fichier .desktop."""
    name = os.path.basename(path).removesuffix(".desktop")
    if "/flatpak/" in path:
        return "flatpak", name
    if "/snapd/" in path:
        return "snap", name.partition("_")[0]
    if path.startswith("/usr/"):
        return "apt", ""
    return "user", name


def commands(source: str, name: str) -> list[str]:
    """Commande de désinstallation."""
    return {
        "apt": ["sudo", "apt", "remove", "--", name],
        "flatpak": ["flatpak", "uninstall", "--", name],
        "snap": ["sudo", "snap", "remove", "--", name],
    }[source]


UPDATE = {
    "apt": ["sudo", "apt", "upgrade"],
    "flatpak": ["flatpak", "update"],
    "snap": ["sudo", "snap", "refresh"],
}
REFRESH = ["sudo", "apt", "update"]
