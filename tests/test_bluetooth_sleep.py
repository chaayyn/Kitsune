from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from gi.repository import GLib

from tests.conftest import call_daemon, needs_dbus, spawn_daemon, stop_process, wait_for_owner


def _run(bus, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, powered: str) -> list[bool]:
    address, connection = bus
    monkeypatch.setenv("DBUS_SYSTEM_BUS_ADDRESS", address)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    fakes = subprocess.Popen([sys.executable, str(Path(__file__).with_name("fake_desktop_services.py")),
                              "--bluez", powered], env=dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address))

    def test(method: str, params: GLib.Variant | None = None):
        return connection.call_sync("org.saturn.Test", "/org/saturn/Test", "org.saturn.Test1", method, params,
                                    None, 0, 5000, None).unpack()

    def state() -> dict:
        return json.loads(test("State")[0])

    def wait(predicate, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while not predicate():
            assert time.monotonic() < deadline, state()
            time.sleep(0.02)

    time.sleep(0.4)
    daemon = spawn_daemon(address)
    try:
        wait_for_owner(connection)
        call_daemon(connection, "SetModuleEnabled", ("bluetooth_sleep", True), "(sb)")
        wait(lambda: list(state()["logind"].values()) == ["sleep/delay"])  # la veille est retenue
        saved = tmp_path / "state" / "saturn" / "bluetooth-sleep.json"

        test("Sleep", GLib.Variant("(b)", (True,)))
        wait(lambda: list(state()["logind"].values()) == [])  # puis relâchée une fois le Bluetooth coupé
        assert state()["bluez"]["powered"] is False
        assert saved.exists() == (powered == "on")
        test("Sleep", GLib.Variant("(b)", (False,)))
        wait(lambda: list(state()["logind"].values()) == ["sleep/delay"])
        time.sleep(0.2)
        assert not saved.exists()
        return state()["bluez"]["changes"]
    finally:
        assert stop_process(daemon) == 0, daemon.stderr.read()
        stop_process(fakes)


@needs_dbus
def test_switched_off_before_sleep_and_back_on(bus, monkeypatch, tmp_path) -> None:
    assert _run(bus, monkeypatch, tmp_path, "on") == [False, True]


@needs_dbus
def test_adapter_already_off_stays_off(bus, monkeypatch, tmp_path) -> None:
    assert _run(bus, monkeypatch, tmp_path, "off") == []  # Saturn ne l'a pas éteint : il ne le rallume pas
