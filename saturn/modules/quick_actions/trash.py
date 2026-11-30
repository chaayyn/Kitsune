"""Corbeille (spécification FreeDesktop) : compter et vider.

Vider est irréversible. On ne touche qu'à de vrais dossiers de corbeille
appartenant à l'utilisateur, et on ne suit jamais un lien symbolique.
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

from gi.repository import Gio

from saturn import paths


def mount_points() -> list[Path]:
    entries, _stamp = Gio.unix_mounts_get()
    return [Path(e.get_mount_path()) for e in entries if not e.is_system_internal()] if entries else []


def _is_own_directory(path: Path) -> bool:
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()


def trash_dirs(mounts: list[Path] | None = None) -> list[Path]:
    """Corbeilles de l'utilisateur : celle du dossier personnel et celles des autres volumes."""
    uid = os.getuid()
    candidates = [paths.data_dir().parent / "Trash"]
    for top in mount_points() if mounts is None else mounts:
        shared = top / ".Trash"
        try:
            info = os.lstat(shared)
            # La spécification exige un vrai dossier avec le bit collant.
            if stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_ISVTX:
                candidates.append(shared / str(uid))
        except OSError:
            pass
        candidates.append(top / f".Trash-{uid}")
    return [path for path in dict.fromkeys(candidates) if _is_own_directory(path)]


def count(dirs: list[Path]) -> int:
    total = 0
    for trash in dirs:
        files = trash / "files"
        if _is_own_directory(files):
            try:
                total += len(os.listdir(files))
            except OSError:
                pass
    return total


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        def retry(function, failed, _exc) -> None:
            # Dossier en lecture seule : on rend le parent modifiable, une seule fois.
            parent = os.path.dirname(failed)
            os.chmod(parent, os.lstat(parent).st_mode | stat.S_IRWXU)
            if not os.path.islink(failed) and os.path.isdir(failed):
                os.chmod(failed, stat.S_IRWXU)
                shutil.rmtree(failed)
            else:
                os.unlink(failed)

        shutil.rmtree(path, onexc=retry)
    else:
        path.unlink()


def empty(dirs: list[Path]) -> tuple[int, int]:
    """Vide les corbeilles ; renvoie (supprimés, échecs)."""
    removed = failed = 0
    for trash in dirs:
        files = trash / "files"
        if not _is_own_directory(files):
            continue
        for name in os.listdir(files):
            try:
                _remove(files / name)
            except OSError:
                failed += 1
                continue
            removed += 1
            info = trash / "info" / f"{name}.trashinfo"
            if _is_own_directory(trash / "info"):
                info.unlink(missing_ok=True)
        if not os.listdir(files):
            (trash / "directorysizes").unlink(missing_ok=True)
    return removed, failed
