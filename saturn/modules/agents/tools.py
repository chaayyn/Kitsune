"""Lecture des fichiers locaux de chaque agent.

On n'y prend que des compteurs, des dates, des états et des dossiers. Les jetons
d'accès (``auth.json``, ``oauth_creds.json``, ``*.key``) ne sont jamais ouverts et le
texte des échanges n'est jamais gardé.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

WEEK = 7 * 86400
#: Sans nouvelle écriture depuis ce délai, une tâche Codex n'est plus considérée en cours.
QUIET = 600.0


@dataclass
class Usage:
    at: float
    input: int
    output: int
    cache: int


@dataclass
class Session:
    id: str
    folder: str
    name: str = ""
    busy: bool = False
    waiting: bool = False
    #: Depuis quand cet état dure.
    since: float = 0.0


@dataclass
class Limit:
    label: str
    percent: float
    resets: float


@dataclass
class FileState:
    offset: int = 0
    inode: int = 0
    size: int = 0
    mtime: float = 0.0
    usage: dict[str, Usage] = field(default_factory=dict)
    info: dict[str, Any] = field(default_factory=dict)


def timestamp(value: Any) -> float:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def count(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0


class LineReader:
    """Lit la suite d'un fichier ``.jsonl`` qui grandit, une ligne complète à la fois."""

    def __init__(self) -> None:
        self.files: dict[Path, FileState] = {}

    def update(self, paths: list[Path], needles: tuple[bytes, ...], parse: Any) -> None:
        for gone in self.files.keys() - set(paths):
            del self.files[gone]
        for path in paths:
            state = self.files.setdefault(path, FileState())
            try:
                stat = path.stat()
                if stat.st_ino != state.inode or stat.st_size < state.offset:
                    state = self.files[path] = FileState(inode=stat.st_ino)  # remplacé ou tronqué
                if stat.st_size == state.size and state.size:
                    continue
                state.mtime, state.size = stat.st_mtime, stat.st_size
                with open(path, "rb") as file:
                    file.seek(state.offset)
                    for line in file:
                        if not line.endswith(b"\n"):
                            break  # encore en cours d'écriture
                        state.offset += len(line)
                        if any(needle in line for needle in needles):
                            try:
                                parse(state, json.loads(line))
                            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                                log.debug("%s : ligne ignorée (%s)", path.name, exc)
            except OSError as exc:
                log.debug("%s : %s", path, exc)


def recent(root: Path, pattern: str, now: float, seconds: float = WEEK) -> list[Path]:
    found = []
    for path in root.glob(pattern):
        try:
            if path.stat().st_mtime > now - seconds:
                found.append(path)
        except OSError:
            continue
    return found


class Tool:
    id = ""
    name = ""

    def __init__(self, home: Path) -> None:
        self.home = home

    @property
    def present(self) -> bool:
        return False

    def sessions(self, now: float) -> list[Session]:
        return []

    def scan(self, now: float) -> None:
        """Met les compteurs à jour. Peut être long la première fois : à appeler hors de la boucle."""

    def usage(self) -> list[Usage]:
        return []

    def limits(self, now: float) -> list[Limit]:
        return []


# -- Claude Code ------------------------------------------------------------------------


class ClaudeCode(Tool):
    id, name = "claude", "Claude Code"

    def __init__(self, home: Path, proc: Path = Path("/proc")) -> None:
        super().__init__(home)
        self.root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")
        self.proc = proc
        self.reader = LineReader()

    @property
    def present(self) -> bool:
        return (self.root / "projects").is_dir()

    def _alive(self, pid: int, started: str) -> bool:
        """Le numéro peut resservir : la date de démarrage du processus doit concorder."""
        try:
            stat = (self.proc / str(pid) / "stat").read_text()
        except OSError:
            return False
        return not started or stat.rpartition(")")[2].split()[19] == started

    def sessions(self, now: float) -> list[Session]:
        found = []
        for path in (self.root / "sessions").glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if not self._alive(int(data["pid"]), str(data.get("procStart", ""))):
                    continue
                status = str(data.get("status", ""))
                found.append(Session(
                    id=str(data["sessionId"]),
                    folder=str(data.get("cwd", "")),
                    name=str(data.get("name") or ""),
                    busy=status == "busy",
                    waiting=status not in {"busy", "idle", ""},
                    since=count(data.get("statusUpdatedAt") or data.get("startedAt")) / 1000,
                ))
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                continue
        return found

    def scan(self, now: float) -> None:
        self.reader.update(recent(self.root / "projects", "**/*.jsonl", now), (b'"usage"',), self._line)

    @staticmethod
    def _line(state: FileState, data: dict[str, Any]) -> None:
        if data.get("type") != "assistant":
            return
        message = data["message"]
        usage = message["usage"]
        # Un même message est écrit plusieurs fois (un bloc par ligne) : le dernier compte.
        state.usage[str(message["id"])] = Usage(
            timestamp(data.get("timestamp")),
            count(usage.get("input_tokens")) + count(usage.get("cache_creation_input_tokens")),
            count(usage.get("output_tokens")),
            count(usage.get("cache_read_input_tokens")),
        )

    def usage(self) -> list[Usage]:
        # Une session reprise recopie l'historique dans un nouveau fichier.
        merged: dict[str, Usage] = {}
        for state in self.reader.files.values():
            merged.update(state.usage)
        return list(merged.values())


# -- Codex --------------------------------------------------------------------------------


class Codex(Tool):
    id, name = "codex", "Codex"

    def __init__(self, home: Path) -> None:
        super().__init__(home)
        self.root = Path(os.environ.get("CODEX_HOME") or home / ".codex")
        self.reader = LineReader()

    @property
    def present(self) -> bool:
        return (self.root / "sessions").is_dir()

    def scan(self, now: float) -> None:
        self.reader.update(
            recent(self.root / "sessions", "**/rollout-*.jsonl", now),
            (b'"token_count"', b'"session_meta"', b'"task_started"', b'"task_complete"', b'"turn_aborted"'),
            self._line,
        )

    @staticmethod
    def _line(state: FileState, data: dict[str, Any]) -> None:
        payload = data["payload"]
        at = timestamp(data.get("timestamp"))
        if data.get("type") == "session_meta":
            state.info.update(id=str(payload.get("id", "")), folder=str(payload.get("cwd", "")))
        elif payload.get("type") in {"task_started", "task_complete", "turn_aborted"}:
            state.info.update(busy=payload["type"] == "task_started", since=at)
        elif payload.get("type") == "token_count":
            last = (payload.get("info") or {}).get("last_token_usage")
            if last:
                cached = count(last.get("cached_input_tokens"))
                state.usage[f"{data.get('timestamp')}"] = Usage(
                    at, max(0, count(last.get("input_tokens")) - cached), count(last.get("output_tokens")), cached)
            if payload.get("rate_limits"):
                state.info["limits"] = (at, payload["rate_limits"])

    def sessions(self, now: float) -> list[Session]:
        return [
            Session(id=state.info["id"], folder=state.info["folder"], busy=True, since=state.info["since"])
            for state in self.reader.files.values()
            if state.info.get("busy") and state.info.get("id") and now - state.mtime < QUIET
        ]

    def usage(self) -> list[Usage]:
        return [usage for state in self.reader.files.values() for usage in state.usage.values()]

    def limits(self, now: float) -> list[Limit]:
        known = [state.info["limits"] for state in self.reader.files.values() if "limits" in state.info]
        if not known:
            return []
        at, data = max(known, key=lambda item: item[0])
        found = []
        for key in ("primary", "secondary"):
            window = data.get(key)
            if not isinstance(window, dict) or not isinstance(window.get("used_percent"), (int, float)):
                continue
            minutes = count(window.get("window_minutes"))
            label = ("Semaine" if minutes >= 10000 else f"{round(minutes / 1440)} jours" if minutes >= 1440
                     else f"{round(minutes / 60)} heures" if minutes else "Limite")
            resets = count(window.get("resets_at")) or (at + count(window.get("resets_in_seconds")))
            # Fenêtre terminée depuis la dernière lecture : le quota est reparti de zéro.
            percent = 0.0 if resets and resets < now else float(window["used_percent"])
            found.append(Limit(label, max(0.0, min(100.0, percent)), float(resets)))
        return found


# -- Gemini CLI -----------------------------------------------------------------------------


class GeminiCli(Tool):
    id, name = "gemini", "Gemini CLI"

    def __init__(self, home: Path) -> None:
        super().__init__(home)
        self.root = home / ".gemini"
        self._files: dict[Path, tuple[float, list[Usage]]] = {}

    @property
    def present(self) -> bool:
        return (self.root / "tmp").is_dir()

    def scan(self, now: float) -> None:
        paths = recent(self.root / "tmp", "*/chats/session-*.json", now)
        self._files = {path: value for path, value in self._files.items() if path in paths}
        for path in paths:
            try:
                mtime = path.stat().st_mtime
                if path in self._files and self._files[path][0] == mtime:
                    continue
                messages = json.loads(path.read_text(encoding="utf-8"))["messages"]
                usage = []
                for message in messages:
                    tokens = message.get("tokens")
                    if isinstance(tokens, dict):
                        cached = count(tokens.get("cached"))
                        usage.append(Usage(timestamp(message.get("timestamp")), max(0, count(tokens.get("input")) - cached),
                                           count(tokens.get("output")) + count(tokens.get("thoughts")), cached))
                self._files[path] = (mtime, usage)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                log.debug("%s : %s", path.name, exc)

    def usage(self) -> list[Usage]:
        return [usage for _mtime, values in self._files.values() for usage in values]


def all_tools(home: Path) -> list[Tool]:
    return [ClaudeCode(home), Codex(home), GeminiCli(home)]


def totals(usage: list[Usage], since: float) -> dict[str, int]:
    kept = [item for item in usage if item.at >= since]
    return {
        "input": sum(u.input for u in kept), "output": sum(u.output for u in kept),
        "cache": sum(u.cache for u in kept), "messages": len(kept),
    }


def midnight(now: float) -> float:
    local = time.localtime(now)
    return time.mktime((local.tm_year, local.tm_mon, local.tm_mday, 0, 0, 0, 0, 0, -1))
