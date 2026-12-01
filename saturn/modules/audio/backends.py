"""Lire et régler le son, par PipeWire (pw-dump, wpctl) ou PulseAudio (pactl).

Les analyses de sortie sont des fonctions pures. Un « volume » est toujours celui
que l'utilisateur voit (échelle cubique), 1.0 = 100 %.
"""

from __future__ import annotations

import codecs
import json
import re
import shutil
from typing import Any, Protocol

from saturn.modules.clipboard.backends import _run


class AudioBackend(Protocol):
    name: str
    #: Commande qui écrit quelque chose à chaque changement.
    watch: tuple[str, ...]

    def follow(self) -> Any:
        """Objet dont ``feed(octets)`` dit si ce qui vient d'arriver concerne le son.

        Nos propres lectures passent aussi dans ce flux (un outil qui se connecte, puis
        s'en va) : les compter relancerait une lecture, sans fin.
        """
        ...

    async def snapshot(self) -> dict[str, Any]: ...
    async def set_volume(self, kind: str, target: str, volume: float) -> None: ...
    async def set_mute(self, kind: str, target: str, muted: bool) -> None: ...
    async def set_default(self, kind: str, target: str) -> None: ...
    async def route(self, stream: str, output: str) -> None: ...


def _volume(props: dict[str, Any]) -> tuple[float, bool]:
    channels = props.get("channelVolumes") or [props.get("volume", 1.0)]
    return round(max(channels) ** (1 / 3), 3), bool(props.get("mute", False))


def parse_pw_dump(objects: list[dict[str, Any]]) -> dict[str, Any]:
    nodes: list[tuple[dict[str, Any], dict[str, Any], tuple[float, bool]]] = []
    defaults: dict[str, str] = {}
    targets: dict[str, str] = {}
    for obj in objects:
        if obj.get("type", "").endswith("Metadata") and (obj.get("props") or {}).get("metadata.name") == "default":
            for entry in obj.get("metadata") or []:
                value = entry.get("value")
                if entry["key"] in {"default.audio.sink", "default.audio.source"} and isinstance(value, dict):
                    defaults[entry["key"].rsplit(".", 1)[1]] = value.get("name", "")
                elif entry["key"] in {"target.object", "target.node"}:
                    targets[str(entry["subject"])] = str(value)
        info = obj.get("info") or {}
        props = info.get("props") or {}
        if str(props.get("media.class", "")).startswith(("Audio/", "Stream/")):
            params = ((info.get("params") or {}).get("Props") or [{}])[0]
            nodes.append((obj, props, _volume(params)))

    def devices(cls: str, default: str) -> list[dict[str, Any]]:
        return [
            {
                "id": str(obj["id"]), "name": props.get("node.name", ""),
                "label": props.get("node.description") or props.get("node.nick") or props.get("node.name", ""),
                "volume": level, "muted": muted, "default": props.get("node.name") == defaults.get(default),
                "serial": str(props.get("object.serial", obj["id"])),
            }
            for obj, props, (level, muted) in nodes
            if props.get("media.class") == cls and not str(props.get("node.name", "")).endswith(".monitor")
        ]

    outputs, inputs = devices("Audio/Sink", "sink"), devices("Audio/Source", "source")
    by_key = {key: out["id"] for out in outputs for key in (out["serial"], out["id"], out["name"])}
    streams = []
    for obj, props, (level, muted) in nodes:
        if props.get("media.class") != "Stream/Output/Audio":
            continue
        app = props.get("application.name") or props.get("node.description") or props.get("node.name", "")
        title = props.get("media.name", "")
        streams.append({
            "id": str(obj["id"]), "app": app, "title": "" if title == app else title, "volume": level, "muted": muted,
            "output": by_key.get(targets.get(str(obj["id"]), ""), ""),
        })
    return {"outputs": outputs, "inputs": inputs, "streams": streams}


class PwMonitor:
    """Suite de tableaux JSON écrite par ``pw-dump --monitor``."""

    #: Ce qui peut changer le mélangeur ; ni les clients, ni les ports, ni les liens.
    KINDS = ("Node", "Device", "Metadata")

    def __init__(self) -> None:
        self._decoder = json.JSONDecoder()
        self._buffer = ""
        self._utf8 = codecs.getincrementaldecoder("utf-8")("replace")
        self._known: set[int] = set()

    def feed(self, data: bytes) -> bool:
        self._buffer += self._utf8.decode(data)
        relevant = False
        while self._buffer:
            text = self._buffer.lstrip()
            try:
                objects, end = self._decoder.raw_decode(text)
            except ValueError:
                if text[:1] not in {"", "["}:  # illisible : on repart du prochain tableau
                    start = text.find("\n[")
                    text = text[start + 1:] if start >= 0 else ""
                    relevant = True
                    if start >= 0:
                        self._buffer = text
                        continue
                self._buffer = text
                break
            self._buffer = text[end:]
            for obj in objects if isinstance(objects, list) else []:
                relevant |= self._object(obj)
        return relevant

    def _object(self, obj: Any) -> bool:
        if not isinstance(obj, dict):
            return False
        number = obj.get("id")
        if "type" not in obj:  # retiré : seul son numéro est donné
            known = number in self._known
            self._known.discard(number)
            return known
        if not str(obj["type"]).endswith(self.KINDS):
            return False
        self._known.add(number)
        return True


class PipeWire:
    name = "pipewire"
    watch = ("pw-dump", "--monitor", "--no-colors")

    def follow(self) -> PwMonitor:
        return PwMonitor()

    async def snapshot(self) -> dict[str, Any]:
        return parse_pw_dump(json.loads(await _run("pw-dump", "--no-colors")))

    async def set_volume(self, kind: str, target: str, volume: float) -> None:
        await _run("wpctl", "set-volume", target, f"{volume:.3f}")

    async def set_mute(self, kind: str, target: str, muted: bool) -> None:
        await _run("wpctl", "set-mute", target, "1" if muted else "0")

    async def set_default(self, kind: str, target: str) -> None:
        await _run("wpctl", "set-default", target)

    async def route(self, stream: str, output: str) -> None:
        if not output:
            await _run("pw-metadata", "-n", "default", "-d", stream, "target.object")
            return
        serial = next((o["serial"] for o in (await self.snapshot())["outputs"] if o["id"] == output), None)
        if serial is None:
            raise RuntimeError("Sortie introuvable")
        await _run("pw-metadata", "-n", "default", stream, "target.object", serial, "Spa:Id")


def parse_pactl(sinks: list, sources: list, inputs: list, info: dict[str, Any]) -> dict[str, Any]:
    def level(entry: dict[str, Any]) -> float:
        values = [int(v["value_percent"].strip().rstrip("%")) for v in (entry.get("volume") or {}).values()]
        return max(values, default=100) / 100

    def devices(entries: list, default: str) -> list[dict[str, Any]]:
        return [
            {"id": str(e["index"]), "name": e["name"], "label": e.get("description") or e["name"],
             "volume": level(e), "muted": bool(e.get("mute")), "default": e["name"] == default, "serial": str(e["index"])}
            for e in entries if not e["name"].endswith(".monitor")
        ]

    outputs = devices(sinks, info.get("default_sink_name", ""))
    default = next((o["id"] for o in outputs if o["default"]), "")
    streams = []
    for entry in inputs:
        props = entry.get("properties") or {}
        app = props.get("application.name") or props.get("media.name", "")
        title = props.get("media.name", "")
        sink = str(entry.get("sink", ""))
        streams.append({
            "id": str(entry["index"]), "app": app, "title": "" if title == app else title, "volume": level(entry),
            "muted": bool(entry.get("mute")), "output": "" if sink == default else sink,
        })
    return {"outputs": outputs, "inputs": devices(sources, info.get("default_source_name", "")), "streams": streams}


class PulseMonitor:
    """Lignes de ``pactl subscribe`` : « Event 'change' on sink #1 »."""

    EVENT = re.compile(rb"on (sink|source|sink-input|server|card)\b(?! #-)")

    def feed(self, data: bytes) -> bool:
        return any(self.EVENT.search(line) for line in data.splitlines())


class Pulse:
    name = "pulseaudio"
    watch = ("pactl", "subscribe")
    _NOUN = {"output": "sink", "input": "source", "stream": "sink-input"}

    async def _json(self, *args: str) -> Any:
        return json.loads(await _run("pactl", "-f", "json", *args))

    def follow(self) -> PulseMonitor:
        return PulseMonitor()

    async def snapshot(self) -> dict[str, Any]:
        return parse_pactl(await self._json("list", "sinks"), await self._json("list", "sources"),
                           await self._json("list", "sink-inputs"), await self._json("info"))

    async def set_volume(self, kind: str, target: str, volume: float) -> None:
        await _run("pactl", f"set-{self._NOUN[kind]}-volume", target, f"{round(volume * 100)}%")

    async def set_mute(self, kind: str, target: str, muted: bool) -> None:
        await _run("pactl", f"set-{self._NOUN[kind]}-mute", target, "1" if muted else "0")

    async def set_default(self, kind: str, target: str) -> None:
        entries = (await self.snapshot())["outputs" if kind == "output" else "inputs"]
        name = next((e["name"] for e in entries if e["id"] == target), target)
        await _run("pactl", f"set-default-{self._NOUN[kind]}", name)

    async def route(self, stream: str, output: str) -> None:
        if not output:
            output = next((o["id"] for o in (await self.snapshot())["outputs"] if o["default"]), "")
        await _run("pactl", "move-sink-input", stream, output)


def find_backend() -> AudioBackend | None:
    if all(shutil.which(tool) for tool in ("pw-dump", "wpctl", "pw-metadata")):
        return PipeWire()
    return Pulse() if shutil.which("pactl") else None
