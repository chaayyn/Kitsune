"""Une image copiée, enregistrée en fichier PNG."""

from __future__ import annotations

import io
import os
import shutil
import time
from pathlib import Path

from gi.repository import GLib

from saturn.modules.clipboard.backends import _run

#: Formats d'image qu'on sait lire, du plus fidèle au moins fidèle.
IMAGE_MIMES = ("image/png", "image/webp", "image/jpeg", "image/bmp", "image/gif", "image/tiff")
MAX_BYTES = 64 * 1024 * 1024


def default_folder() -> Path:
    pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or str(Path.home())
    return Path(pictures) / "Images collées"


def folder_from(setting: str) -> Path:
    return Path(os.path.expanduser(setting.strip())) if setting.strip() else default_folder()


def to_png(data: bytes) -> bytes:
    """Convertit en PNG (lève ValueError si ce n'est pas une image)."""
    if not data or len(data) > MAX_BYTES:
        raise ValueError("image vide ou trop grande")
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            if image.format == "PNG":
                return data
            out = io.BytesIO()
            (image if image.mode in ("RGB", "RGBA", "L", "LA", "P") else image.convert("RGBA")).save(out, "PNG")
            return out.getvalue()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("ce n'est pas une image lisible") from exc


def save_png(data: bytes, folder: Path) -> Path:
    """Écrit l'image sous un nom daté, sans jamais remplacer un fichier."""
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d à %H.%M.%S")
    for number in range(1, 1000):
        name = f"Image collée {stamp}.png" if number == 1 else f"Image collée {stamp} ({number}).png"
        target = folder / name
        try:
            with open(target, "xb") as file:
                file.write(data)
            return target
        except FileExistsError:
            continue
    raise OSError("aucun nom libre")


async def read_clipboard_image(session: str) -> bytes | None:
    """Hors GNOME : wl-paste sous Wayland, xclip sous X11. ``None`` si aucune image."""
    if session == "wayland" and shutil.which("wl-paste"):
        types = (await _run("wl-paste", "--list-types")).decode(errors="replace").split()
        mime = next((m for m in IMAGE_MIMES if m in types), None)
        return await _run("wl-paste", "--no-newline", "--type", mime) if mime else None
    if shutil.which("xclip"):
        types = (await _run("xclip", "-selection", "clipboard", "-t", "TARGETS", "-o")).decode(errors="replace").split()
        mime = next((m for m in IMAGE_MIMES if m in types), None)
        return await _run("xclip", "-selection", "clipboard", "-t", mime, "-o") if mime else None
    return None
