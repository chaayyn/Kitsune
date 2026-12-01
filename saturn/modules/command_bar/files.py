"""Index des noms de fichiers, gardé en mémoire le temps de s'en servir."""

from __future__ import annotations

import os
import time
import unicodedata
from pathlib import Path

MAX_FILES = 80_000
MAX_DEPTH = 9
#: Dossiers de machines, jamais ce que l'on cherche.
SKIP = {"node_modules", "__pycache__", "site-packages", "venv", "target", "dist", "build", "snap", "Trash"}


def fold(text: str) -> str:
    if text.isascii():
        return text.lower()
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()


def build(roots: list[Path], limit: int = MAX_FILES) -> list[tuple[str, str]]:
    """``(nom sans accents, chemin)``, dossiers compris, les moins profonds d'abord."""
    found: list[tuple[str, str]] = []
    seen: set[tuple[int, int]] = set()
    queue: list[tuple[str, int]] = [(str(root), 0) for root in roots]
    at = 0
    while at < len(queue) and len(found) < limit:
        folder, depth = queue[at]
        at += 1
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name.startswith("."):
                        continue
                    found.append((fold(entry.name), entry.path))
                    if len(found) >= limit:
                        break
                    # Les liens ne sont pas suivis : ils tournent en rond ou mènent à un autre disque.
                    if depth < MAX_DEPTH and entry.name not in SKIP and entry.is_dir(follow_symlinks=False):
                        stat = entry.stat(follow_symlinks=False)
                        if (stat.st_dev, stat.st_ino) not in seen:
                            seen.add((stat.st_dev, stat.st_ino))
                            queue.append((entry.path, depth + 1))
        except OSError:
            continue
        if at % 200 == 0:
            time.sleep(0)  # laisse la main à la boucle du démon
    return found


def search(index: list[tuple[str, str]], words: list[str], limit: int = 12) -> list[tuple[float, str]]:
    """Tous les mots doivent être dans le nom ; le plus court et le moins profond d'abord."""
    results = []
    for name, path in index:
        if all(word in name for word in words):
            score = 40.0 - min(20.0, len(name) / 4) - path.count("/")
            if name.startswith(words[0]):
                score += 20
            if name.rpartition(".")[0] == " ".join(words) or name == " ".join(words):
                score += 25
            results.append((score, path))
    results.sort(key=lambda item: (-item[0], item[1]))
    return results[:limit]
