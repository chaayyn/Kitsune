from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import textwrap
import time
from pathlib import Path
from typing import Any

import pytest

from saturn.config import Config
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.audio.backends import parse_pactl, parse_pw_dump
from saturn.modules.audio.module import AudioModule
from saturn.registry import Registry
from tests.conftest import ROOT


def _node(id_: int, cls: str, volume: float = 1.0, **props: Any) -> dict[str, Any]:
    return {"id": id_, "type": "PipeWire:Interface:Node", "info": {
        "props": {"media.class": cls, "object.serial": id_ + 100, **props},
        "params": {"Props": [{"channelVolumes": [volume**3], "mute": False}]}}}


def test_pipewire_parsing() -> None:
    dump = [
        _node(1, "Audio/Sink", 0.5, **{"node.name": "hp", "node.description": "Haut-parleurs"}),
        _node(2, "Audio/Sink", **{"node.name": "casque", "node.description": "Casque"}),
        _node(3, "Audio/Source", **{"node.name": "mic"}),
        _node(9, "Audio/Source", **{"node.name": "hp.monitor"}),
        _node(4, "Stream/Output/Audio", 1.2, **{"application.name": "Lecteur", "media.name": "Titre"}),
        _node(5, "Stream/Input/Audio", **{"application.name": "Enregistreur"}),
        _node(6, "Video/Source", **{"node.name": "cam"}),
        {"id": 8, "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": "default"}, "metadata": [
            {"subject": 0, "key": "default.audio.sink", "value": {"name": "casque"}},
            {"subject": 4, "key": "target.object", "value": 101}]},
    ]
    state = parse_pw_dump(dump)
    assert [(o["label"], o["volume"], o["default"]) for o in state["outputs"]] == [
        ("Haut-parleurs", 0.5, False), ("Casque", 1.0, True)]
    assert [i["name"] for i in state["inputs"]] == ["mic"]
    assert state["streams"] == [{"id": "4", "app": "Lecteur", "title": "Titre", "volume": 1.2, "muted": False,
                                 "output": "1"}]
    assert parse_pw_dump([]) == {"outputs": [], "inputs": [], "streams": []}


def test_pulse_parsing() -> None:
    state = parse_pactl(
        [{"index": 0, "name": "hp", "description": "Haut-parleurs", "mute": True,
          "volume": {"front-left": {"value_percent": "40%"}, "front-right": {"value_percent": " 42%"}}}],
        [{"index": 1, "name": "mic", "volume": {}}, {"index": 2, "name": "hp.monitor"}],
        [{"index": 7, "sink": 0, "mute": False, "volume": {"mono": {"value_percent": "130%"}},
          "properties": {"application.name": "Lecteur", "media.name": "Lecteur"}}],
        {"default_sink_name": "hp", "default_source_name": "mic"})
    assert state["outputs"][0]["volume"] == 0.42 and state["outputs"][0]["muted"] and state["outputs"][0]["default"]
    assert [i["name"] for i in state["inputs"]] == ["mic"]
    assert state["streams"][0]["volume"] == 1.3 and state["streams"][0]["title"] == "" and state["streams"][0]["output"] == ""


class FakeBackend:
    name = "fake"
    watch = ("sleep", "60")

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.inputs = [self._dev("10", "interne", True)]

    @staticmethod
    def _dev(id_: str, name: str, default: bool) -> dict[str, Any]:
        return {"id": id_, "name": name, "label": name, "volume": 0.5, "muted": False, "default": default, "serial": id_}

    async def snapshot(self) -> dict[str, Any]:
        return {"outputs": [self._dev("1", "hp", True), self._dev("2", "casque", False), self._dev("3", "hdmi", False)],
                "inputs": self.inputs,
                "streams": [{"id": "7", "app": "Lecteur", "title": "", "volume": 1.0, "muted": False, "output": ""}]}

    def __getattr__(self, name: str):
        async def record(*args: Any) -> None:
            self.calls.append((name, *args))
        return record


def test_audio_rules(env, monkeypatch) -> None:
    backend = FakeBackend()
    monkeypatch.setattr(AudioModule, "backend_factory", staticmethod(lambda: backend))

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("audio", True)

        async def call(action: str, **params):
            return await manager.call_action("audio", action, params)

        assert (await call("status"))["output"] == "hp"
        await call("set", volume=4.0)  # la sortie ne dépasse pas 100 %
        await call("set", volume=4.0, kind="stream", target="7")  # une appli, si, jusqu'au réglage
        await call("set", muted=True, kind="input", target="10")
        assert backend.calls == [("set_volume", "output", "1", 1.0), ("set_volume", "stream", "7", 1.5),
                                 ("set_mute", "input", "10", True)]
        # Un identifiant inconnu (ou une option déguisée) n'atteint jamais les outils.
        backend.calls.clear()
        for bad in ({"volume": 1, "kind": "output", "target": "--help"}, {"volume": True}, {},
                    {"volume": 0.5, "kind": "carte"}, {"volume": 0.5, "kind": "stream"}):
            with pytest.raises(ActionError):
                await call("set", **bad)
        assert backend.calls == []

        manager.set_setting("audio", "hidden_outputs", ["casque"])
        await call("next_output")
        assert backend.calls[-1] == ("set_default", "output", "3")
        await call("route", target="7", output="2")
        await call("route", target="7", output="")
        assert backend.calls[-2:] == [("route", "7", "2"), ("route", "7", "")]

        # Micro préféré : repris quand il apparaît, pas en boucle ensuite.
        manager.set_setting("audio", "preferred_mic", "usb")
        module = manager._running["audio"][0]
        backend.calls.clear()
        await module._apply_preferred()
        backend.inputs = [FakeBackend._dev("10", "interne", True), FakeBackend._dev("11", "usb", False)]
        await module._apply_preferred()
        await module._apply_preferred()
        assert backend.calls == [("set_default", "input", "11")]
        await manager.stop()

    asyncio.run(scenario())


def test_no_sound_server(env, monkeypatch) -> None:
    monkeypatch.setattr(AudioModule, "backend_factory", staticmethod(lambda: None))

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("audio", True)
        assert await manager.call_action("audio", "status", {}) == {"available": False}
        with pytest.raises(ActionError):
            await manager.call_action("audio", "set", {"volume": 0.5})
        await manager.stop()

    asyncio.run(scenario())


# -- un vrai PipeWire, privé : profil « policy » (aucune carte son), sorties virtuelles ----------

TOOLS = ("pipewire", "wireplumber", "pw-cli", "pw-dump", "pw-metadata", "wpctl", "pw-cat", "dbus-run-session")

CHECK = textwrap.dedent("""
    import asyncio
    from gi.events import GLibEventLoop
    from gi.repository import GLib
    from saturn.config import Config
    from saturn.desktop import Desktop, Environment, Family, SessionType
    from saturn.manager import ModuleManager
    from saturn.registry import Registry

    async def main():
        m = ModuleManager(Registry(), Config.load(), Environment(Desktop.SWAY, Family.WLROOTS, SessionType.WAYLAND))
        m.discover()
        events = []
        m.event_listeners.append(lambda mid, ev, d: events.append(ev) if mid == "audio" else None)
        await m.set_enabled("audio", True)
        call = lambda a, **p: m.call_action("audio", a, p)
        for _ in range(60):
            s = await call("status")
            if s["available"] and len(s["outputs"]) == 2 and s["streams"] and s["output"]:
                break
            await asyncio.sleep(0.2)
        names = [o["name"] for o in s["outputs"]]
        assert sorted(names) == ["saturn-a", "saturn-b"], s   # aucune vraie carte
        s = await call("set", volume=0.3)
        assert abs(s["volume"] - 0.3) < 0.01, s
        assert (await call("set", muted=True))["muted"] is True
        assert (await call("set", volume=3, muted=False))["volume"] == 1.0
        first, other = s["output"], next(o for o in s["outputs"] if not o["default"])
        assert (await call("next_output"))["output"] != first
        stream = s["streams"][0]
        s = await call("set", kind="stream", target=stream["id"], volume=1.4)
        assert abs(s["streams"][0]["volume"] - 1.4) < 0.01, s
        s = await call("route", target=stream["id"], output=other["id"])
        assert s["streams"][0]["output"] == other["id"], s
        assert (await call("route", target=stream["id"]))["streams"][0]["output"] == ""
        await asyncio.sleep(0.6)
        assert "changed" in events and "selected" in events
        await m.stop()
        print("ok")

    asyncio.run(main(), loop_factory=lambda: GLibEventLoop(GLib.MainContext.default()))
""")


@pytest.mark.skipif(not all(shutil.which(t) for t in TOOLS), reason="PipeWire absent")
def test_real_private_pipewire(tmp_path: Path) -> None:
    runtime = Path("/tmp") / f"saturn-pw-{os.getpid()}"
    runtime.mkdir(mode=0o700)
    script = tmp_path / "check.py"
    script.write_text(CHECK)
    shell = textwrap.dedent(f"""
        timeout 45 pipewire >/dev/null 2>&1 &
        sleep 0.6
        timeout 45 wireplumber --profile policy >/dev/null 2>&1 &
        sleep 1
        for n in a b; do
          timeout 3 pw-cli create-node adapter "{{ factory.name=support.null-audio-sink node.name=saturn-$n node.description=Sortie-$n media.class=Audio/Sink object.linger=true audio.position=[ FL FR ] }}" </dev/null >/dev/null 2>&1
        done
        (head -c 90000000 /dev/zero | timeout 45 pw-cat -p --raw --rate 48000 --channels 2 --format s16 -) >/dev/null 2>&1 &
        sleep 1
        timeout 35 python3 {script}; R=$?
        kill $(jobs -p) 2>/dev/null
        pkill -P $$ 2>/dev/null
        exit $R
    """)
    env = dict(os.environ, XDG_RUNTIME_DIR=str(runtime), PIPEWIRE_RUNTIME_DIR=str(runtime), PYTHONPATH=str(ROOT))
    for key in ("PIPEWIRE_REMOTE", "PULSE_SERVER", "PULSE_RUNTIME_PATH"):
        env.pop(key, None)
    try:
        done = subprocess.run(["dbus-run-session", "--", "bash", "-c", shell], env=env, capture_output=True, text=True,
                              timeout=60)
        assert done.returncode == 0 and "ok" in done.stdout, done.stdout[-800:] + done.stderr[-2500:]
    finally:
        time.sleep(0.2)
        shutil.rmtree(runtime, ignore_errors=True)




def test_monitor_ignores_its_own_readings() -> None:
    from saturn.modules.audio.backends import PulseMonitor, PwMonitor

    monitor = PwMonitor()
    node = json.dumps([{"id": 4, "type": "PipeWire:Interface:Node", "info": {"props": {"x": "é"}}}], indent=1, ensure_ascii=False).encode()
    assert monitor.feed(node[:20]) is False  # tableau incomplet
    assert monitor.feed(node[20:]) is True
    client = [{"id": 99, "type": "PipeWire:Interface:Client", "info": {}}]
    assert monitor.feed(json.dumps(client).encode()) is False
    assert monitor.feed(b'\n[ { "id": 99, "info": null } ]') is False  # un client s'en va
    assert monitor.feed(json.dumps([{"id": 4, "info": None}]).encode()) is True  # un nœud s'en va
    assert monitor.feed(json.dumps([{"id": 9, "type": "PipeWire:Interface:Metadata", "metadata": []}]).encode()) is True
    assert monitor.feed(b"bruit\n" + node) is True and monitor.feed(json.dumps(client).encode()) is False
    pulse = PulseMonitor()
    assert pulse.feed(b"Event 'change' on sink #1\n") and pulse.feed(b"Event 'new' on sink-input #8\n")
    assert not pulse.feed(b"Event 'new' on client #77\nEvent 'remove' on client #77\n")
