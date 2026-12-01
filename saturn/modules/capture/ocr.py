"""Lecture du texte d'une image par Tesseract, sur cet ordinateur."""

from __future__ import annotations

import asyncio
import contextlib
import re
import shutil
from pathlib import Path

from gi.repository import GLib

TIMEOUT = 40.0
PACKAGE = "tesseract-ocr"
#: Les petites lettres d'un écran se lisent mieux agrandies.
SCALE_UNDER = 1600


class OcrUnavailable(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("tesseract") is not None


async def _run(*args: str, data: bytes | None = None) -> tuple[int, bytes, bytes]:
    process = await asyncio.create_subprocess_exec(
        "tesseract", *args, stdin=asyncio.subprocess.PIPE if data is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(process.communicate(data), TIMEOUT)
    except (TimeoutError, asyncio.CancelledError):
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise
    return process.returncode or 0, out, err


async def languages() -> list[str]:
    _code, out, err = await _run("--list-langs")
    lines = (out or err).decode(errors="replace").splitlines()
    return [line.strip() for line in lines if re.fullmatch(r"[A-Za-z_]{3,}", line.strip()) and line.strip() != "osd"]


def choose(wanted: str, installed: list[str]) -> str:
    """Langues demandées qui sont installées ; à défaut, la première installée."""
    kept = [lang for lang in re.split(r"[+,\s]+", wanted) if lang in installed]
    if kept:
        return "+".join(dict.fromkeys(kept))
    return "eng" if "eng" in installed else installed[0] if installed else ""


def enlarge(path: Path) -> bytes:
    """Image agrandie en PNG ; telle quelle si elle est déjà grande ou si GdkPixbuf manque."""
    try:
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        image = GdkPixbuf.Pixbuf.new_from_file(str(path))
        if image.get_width() < SCALE_UNDER:
            image = image.scale_simple(image.get_width() * 2, image.get_height() * 2, GdkPixbuf.InterpType.BILINEAR)
        _ok, data = image.save_to_bufferv("png", [], [])
        return bytes(data)
    except (ImportError, ValueError, GLib.Error):
        return path.read_bytes()


def tidy(text: str, keep_lines: bool) -> str:
    """Retire le saut de page et les blancs en trop ; recolle les lignes si demandé."""
    lines = [line.rstrip() for line in text.replace("\f", "").splitlines()]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if keep_lines:
        return text
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # mot coupé en fin de ligne
    return re.sub(r"(?<!\n)\n(?!\n)", " ", text)


async def read(path: Path, wanted: str, keep_lines: bool) -> str:
    if not available():
        raise OcrUnavailable(f"Tesseract n'est pas installé (paquet {PACKAGE})")
    installed = await languages()
    language = choose(wanted, installed)
    if not language:
        raise OcrUnavailable("Tesseract n'a aucune langue installée (paquet tesseract-ocr-fra)")
    data = await asyncio.to_thread(enlarge, path)
    code, out, err = await _run("stdin", "stdout", "-l", language, data=data)
    if code != 0:
        raise RuntimeError(err.decode(errors="replace").strip().splitlines()[-1:] or "Lecture impossible")
    return tidy(out.decode(errors="replace"), keep_lines)
