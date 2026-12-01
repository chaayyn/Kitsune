"""Réseau, températures et alertes."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from saturn.config import Config
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.alerts import module as alerts
from saturn.modules.network import module as network
from saturn.modules.sensors import readings
from saturn.modules.sensors.module import SensorsModule
from saturn.registry import Registry



def put(root: Path, path: str, text: str) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text)


ROUTES = (
    "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n"
    "eth0\t00000000\t0100A8C0\t0003\t0\t0\t100\t00000000\t0\t0\t0\n"
    "wlan0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0\n"
    "wlan0\t0001A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\t0\t0\t0\n"
)


def test_network_parsing() -> None:
    assert network.parse_routes(ROUTES) == ("eth0", "192.168.0.1")
    assert network.parse_routes("Iface\n") == ("", "")
    text = (
        "fe800000000000000000000000000001 02 40 20 80 eth0\n"
        "fd000000000000000000000000000001 02 40 00 00 eth0\n"
        "2a010000000000000000000000000001 02 40 00 00 eth0\n"
        "2a010000000000000000000000000002 02 40 00 01 eth0\n"
        "00000000000000000000000000000001 01 80 10 80 lo\n")
    assert network.parse_if_inet6(text) == {"eth0": "2a01::2"}


def test_network_module(env, isolated_xdg: Path, tmp_path: Path, monkeypatch) -> None:
    put(tmp_path, "proc/net/route", ROUTES)
    put(tmp_path, "proc/net/if_inet6", "")
    for name, extra in (("eth0", "device"), ("wlan0", "wireless"), ("docker0", "bridge"), ("wg0", ""), ("lo", "")):
        base = f"sys/class/net/{name}"
        put(tmp_path, f"{base}/operstate", "up" if name != "wg0" else "unknown")
        put(tmp_path, f"{base}/statistics/rx_bytes", "1000")
        put(tmp_path, f"{base}/statistics/tx_bytes", "500")
        if extra:
            (tmp_path / base / extra).mkdir()
    monkeypatch.setattr(network.NetworkModule, "root", tmp_path)
    monkeypatch.setattr(network.NetworkModule, "address4", staticmethod(lambda name: {"eth0": "192.168.0.9", "wg0": "10.0.0.2"}.get(name, "")))

    async def named(self):
        return "Maison"

    copied: list[str] = []

    async def copy(_ctx, text):
        copied.append(text)
        return True

    monkeypatch.setattr(network.NetworkModule, "_network_name", named)
    monkeypatch.setattr(network, "copy_text", copy)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("network", True)
        state = await manager.call_action("network", "status", {})
        assert [(i["name"], i["kind"], i["up"]) for i in state["interfaces"]] == [
            ("eth0", "ethernet", True), ("wg0", "vpn", True), ("wlan0", "wifi", True)]
        assert (state["ipv4"], state["gateway"], state["name"], state["down"]) == ("192.168.0.9", "192.168.0.1", "Maison", 0.0)
        await asyncio.sleep(0.3)
        put(tmp_path, "sys/class/net/eth0/statistics/rx_bytes", "301000")
        fast = await manager.call_action("network", "status", {})
        assert 300000 < fast["down"] < 1100000
        # Une seconde interface qui regarde au même instant ne remet pas le débit à zéro.
        assert (await manager.call_action("network", "status", {}))["down"] == fast["down"]
        assert (await manager.call_action("network", "copy", {}))["text"] == "192.168.0.9" and copied == ["192.168.0.9"]
        for bad in ({"what": "mac"}, {"what": "ipv6"}):
            with pytest.raises(ActionError):
                await manager.call_action("network", "copy", bad)
        manager.set_setting("network", "virtual", True)
        assert "docker0" in {i["name"] for i in (await manager.call_action("network", "status", {}))["interfaces"]}
        put(tmp_path, "proc/net/route", "")
        offline = await manager.call_action("network", "status", {})
        assert offline["connected"] is False and offline["ipv4"] == ""
        await manager.stop()

    asyncio.run(scenario())


def machine(root: Path) -> None:
    for chip, name, files in (
        (0, "acpitz", {"temp1_input": "38000"}),
        (1, "k10temp", {"temp1_input": "61500", "temp1_label": "Tctl", "temp3_input": "70000", "temp3_label": "Tccd1"}),
        (2, "nvme", {"temp1_input": "35850", "temp1_label": "Composite", "temp1_crit": "84850", "temp2_input": "90000"}),
        (3, "nvme", {"temp1_input": "41000", "temp1_label": "Composite"}),
        (4, "amdgpu", {"temp1_input": "0"}),  # carte endormie
        (5, "casse", {"temp1_input": "-273000", "temp2_input": "abc", "fan1_input": "0"}),
        (6, "asus", {"fan1_input": "2400", "fan1_label": "cpu_fan"}),
    ):
        put(root, f"sys/class/hwmon/hwmon{chip}/name", name)
        for file, text in files.items():
            put(root, f"sys/class/hwmon/hwmon{chip}/{file}", text)


def test_sensors(tmp_path: Path) -> None:
    machine(tmp_path)
    found = readings.temperatures(tmp_path)
    assert [(t["label"], t["value"]) for t in found] == [
        ("Processeur", 61.5), ("SSD 1", 35.85), ("SSD 2", 41.0), ("Carte mère", 38.0)]
    assert found[1]["critical"] == 84.85 and readings.cpu_temperature(tmp_path) == 61.5
    assert [(f["label"], f["rpm"]) for f in readings.fans(tmp_path)] == [("Ventilateur 1", 0.0), ("cpu_fan", 2400.0)]


def test_sensors_fallback(tmp_path: Path) -> None:
    put(tmp_path, "sys/class/thermal/thermal_zone0/type", "cpu_thermal")
    put(tmp_path, "sys/class/thermal/thermal_zone0/temp", "48312")
    assert readings.temperatures(tmp_path)[0]["label"] == "Processeur"
    assert readings.cpu_temperature(tmp_path / "vide") is None and readings.fans(tmp_path) == []


def test_sensors_module_says_when_nothing_is_there(env, isolated_xdg: Path, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(SensorsModule, "root", tmp_path)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("sensors", True)
        assert manager.state("sensors").notice
        assert await manager.call_action("sensors", "status", {}) == {"temperatures": [], "fans": []}
        await manager.stop()

    asyncio.run(scenario())


def test_trigger_holds_then_stays_quiet() -> None:
    trigger = alerts.Trigger(alerts.Rule("x", "X", hold=60, margin=10))
    assert not trigger.update(5, 0) and not trigger.update(5, 59)
    assert not trigger.update(-1, 60)  # pointe : le compte repart
    assert not trigger.update(5, 61) and trigger.update(5, 121) and trigger.active
    assert not trigger.update(5, 200)
    assert not trigger.update(-5, 210) and trigger.active and not trigger.update(5, 300)  # oscille autour du seuil
    assert not trigger.update(-11, 310) and not trigger.active
    assert not trigger.update(5, 320) and trigger.update(5, 380)
    assert trigger.update(5, 380 + alerts.REMIND)
    assert not trigger.update(None, 9000) and not trigger.active


def test_alerts_module(env, isolated_xdg: Path, tmp_path: Path, monkeypatch) -> None:
    machine(tmp_path)
    put(tmp_path, "proc/meminfo", "MemTotal: 1000 kB\nMemAvailable: 500 kB\n")
    put(tmp_path, "sys/class/power_supply/BAT0/type", "Battery")
    put(tmp_path, "sys/class/power_supply/BAT0/capacity", "12")
    put(tmp_path, "sys/class/power_supply/BAT0/status", "Discharging")
    sent: list[tuple[str, str]] = []

    async def notify(_self, title, body, _icon):
        sent.append((title, body))

    monkeypatch.setattr(alerts.AlertsModule, "root", tmp_path)
    monkeypatch.setattr(alerts.AlertsModule, "_notify", notify)
    monkeypatch.setattr(alerts, "PERIOD", 0.05)
    monkeypatch.setattr(alerts, "RULES", {k: alerts.Rule(r.id, r.title, 0.0, r.margin) for k, r in alerts.RULES.items()})

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        manager.set_setting("alerts", "disk", False)
        await manager.set_enabled("alerts", True)
        await asyncio.sleep(0.2)
        assert sent == [("Batterie faible", "Il reste 12 %")]  # une seule fois
        put(tmp_path, "proc/meminfo", "MemTotal: 1000 kB\nMemAvailable: 20 kB\n")
        put(tmp_path, "sys/class/hwmon/hwmon1/temp1_input", "95000")
        await asyncio.sleep(0.2)
        assert sorted(sent[1:]) == [("Mémoire presque pleine", "98 % utilisés"), ("Température élevée", "95 °C")]
        state = await manager.call_action("alerts", "status", {})
        assert state["active"] == ["battery", "memory", "temperature"] and state["values"]["battery"] == 12
        put(tmp_path, "sys/class/power_supply/BAT0/status", "Charging")
        put(tmp_path, "sys/class/power_supply/BAT0/capacity", "85")
        manager.set_setting("alerts", "battery_full", True)
        await asyncio.sleep(0.2)
        assert sent[-1] == ("Batterie chargée", "85 %")
        manager.set_setting("alerts", "memory", False)
        await asyncio.sleep(0.15)
        assert "memory" not in (await manager.call_action("alerts", "status", {}))["active"]
        await manager.stop()

    asyncio.run(scenario())
