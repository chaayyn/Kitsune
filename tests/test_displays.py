from __future__ import annotations

import asyncio
import json
import os
import stat
import textwrap
from pathlib import Path

import pytest

from saturn.config import Config
from saturn.desktop import Desktop, Environment, Family, SessionType
from saturn.manager import ModuleManager
from saturn.modules.displays import module as displays_module
from saturn.modules.displays import sources
from saturn.registry import Registry

DETECT_V2 = """\
Display 1
   I2C bus:          /dev/i2c-5
   DRM_connector:    card1-HDMI-A-1
   Monitor:          DEL:DELL U2415:7MT0186L0QKL
   VCP version:      2.1

Invalid display
   I2C bus:          /dev/i2c-7
   DRM_connector:    card1-eDP-1
   EDID synopsis:
      Mfg id:        CSO
"""

DETECT_V1 = """\
Display 1
   I2C bus:  /dev/i2c-3
   DRM connector:           card0-DP-2
   Monitor:                 GSM:LG ULTRAGEAR:
"""

XRANDR = """\
Screen 0: minimum 320 x 200, current 3840 x 1080, maximum 16384 x 16384
eDP-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 344mm x 194mm
HDMI-1 connected 1920x1080+1920+0 (normal left inverted right x axis y axis) 527mm x 296mm
DP-1 disconnected (normal left inverted right x axis y axis)
DP-2 connected (normal left inverted right x axis y axis)
"""


def test_parsers() -> None:
    v2 = sources.parse_ddc_detect(DETECT_V2)
    assert [(d.bus, d.connector, d.vendor, d.model, d.serial) for d in v2] == [
        (5, "HDMI-A-1", "DEL", "DELL U2415", "7MT0186L0QKL")]  # l'écran invalide est ignoré
    v1 = sources.parse_ddc_detect(DETECT_V1)
    assert (v1[0].bus, v1[0].connector, v1[0].model, v1[0].serial) == (3, "DP-2", "LG ULTRAGEAR", "")
    assert sources.parse_vcp("VCP 10 C 50 100\n") == (50, 100)
    assert sources.parse_vcp("VCP 10 ERR\n") is None and sources.parse_vcp("VCP 10 C 5 0") is None

    xr = sources.parse_xrandr(XRANDR)
    assert [(m.connector, m.builtin) for m in xr] == [("eDP-1", True), ("HDMI-1", False)]  # DP-2 éteint

    wlr = sources.parse_wlr_randr(json.dumps([
        {"name": "DP-1", "make": "Dell Inc.", "model": "DELL U2415", "serial": "7MT0186L0QKL", "enabled": True,
         "description": "Dell Inc. DELL U2415 7MT0186L0QKL (DP-1)"},
        {"name": "HDMI-A-1", "enabled": False}]))
    assert [(m.connector, m.id) for m in wlr] == [("DP-1", "Dell Inc.:DELL U2415:7MT0186L0QKL")]
    kde = sources.parse_kscreen(json.dumps({"outputs": [
        {"name": "eDP-1", "connected": True, "enabled": True, "type": 7},
        {"name": "DP-3", "connected": True, "enabled": True, "type": 14},
        {"name": "DP-4", "connected": False, "enabled": False}]}))
    assert [(m.connector, m.builtin) for m in kde] == [("eDP-1", True), ("DP-3", False)]
    assert sources.parse_wlr_randr("pas du json") == [] and sources.parse_kscreen("[]") == []

    mutter = (1, [
        (("eDP-1", "CSO", "0x1509", "0x00000000"), [], {"display-name": "Affichage intégré", "is-builtin": True}),
        (("HDMI-1", "DEL", "DELL U2415", "7MT0186L0QKL"), [], {"display-name": "Dell 24\""}),
        (("DP-1", "GSM", "LG", "123"), [], {"display-name": "LG"}),
    ], [(0, 0, 1.0, 0, True, [("eDP-1", "CSO", "0x1509", "0x00000000")], {}),
        (1920, 0, 1.0, 0, False, [("HDMI-1", "DEL", "DELL U2415", "7MT0186L0QKL")], {})], {})
    found = sources.parse_mutter(mutter)
    assert [(m.connector, m.label, m.builtin) for m in found] == [
        ("eDP-1", "Affichage intégré", True), ("HDMI-1", "Dell 24\"", False)]  # DP-1 branché mais éteint
    assert found[0].id == "CSO:0x1509"  # pas de numéro de série : fabricant et modèle
    assert sources.match_ddc(found[1], sources.parse_ddc_detect(DETECT_V2)).bus == 5  # par le numéro de série


def _fake_bin(folder: Path, log: Path) -> None:
    folder.mkdir()
    scripts = {
        "xrandr": f"""\
            #!/bin/sh
            echo "xrandr $*" >> {log}
            [ "$1" = "--query" ] && cat <<'END'
            {XRANDR.replace(chr(10), chr(10) + "            ")}
            END
            exit 0""",
        "ddcutil": f"""\
            #!/bin/sh
            echo "ddcutil $*" >> {log}
            case "$*" in
              "detect --brief") printf 'Display 1\\n   I2C bus:  /dev/i2c-5\\n   DRM connector: card0-HDMI-1\\n   Monitor: DEL:DELL U2415:7MT\\n' ;;
              *getvcp*) echo "VCP 10 C 40 100" ;;
              *setvcp*) sleep 0.2 ;;
            esac""",
    }
    for name, body in scripts.items():
        path = folder / name
        path.write_text(textwrap.dedent(body))
        path.chmod(path.stat().st_mode | stat.S_IEXEC)


def test_x11_ddc_gamma_names_and_restore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log = tmp_path / "calls.log"
    _fake_bin(tmp_path / "bin", log)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    monkeypatch.setattr(displays_module, "backlight_level", lambda _t: -1.0)  # pas d'écran intégré réglable
    x11 = Environment(Desktop.XFCE, Family.OTHER, SessionType.X11, "XFCE")

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), x11)
        manager.discover()
        await manager.set_enabled("displays", True)
        call = lambda action, **p: manager.call_action("displays", action, p)  # noqa: E731
        state = await call("status")
        assert [(m["connector"], m["method"]) for m in state["monitors"]] == [("eDP-1", "gamma"), ("HDMI-1", "gamma")]
        for _ in range(100):  # ddcutil detect tourne en tâche de fond
            await asyncio.sleep(0.02)
            if not (await call("status"))["detecting"]:
                break
        state = await call("status")
        hdmi = next(m for m in state["monitors"] if m["connector"] == "HDMI-1")
        assert (hdmi["method"], hdmi["level"]) == ("ddc", 0.4)

        await call("set", id=hdmi["id"], value=0.5)
        await asyncio.sleep(0.05)  # ddcutil est en train d'écrire…
        for value in (0.6, 0.7, 0.8):  # … pendant que le curseur avance : seule la dernière valeur repart
            await call("set", id=hdmi["id"], value=value)
        await asyncio.sleep(0.8)
        sets = [line.rsplit(" ", 1)[1] for line in log.read_text().splitlines() if "setvcp" in line]
        assert sets == ["50", "80"]
        hdmi = next(m for m in (await call("status"))["monitors"] if m["id"] == hdmi["id"])
        assert hdmi["level"] == 0.8

        state = await call("set", id="eDP-1", value=0.1)
        assert next(m for m in state["monitors"] if m["id"] == "eDP-1")["level"] == displays_module.MIN_SOFT
        assert "xrandr --output eDP-1 --brightness 0.30" in log.read_text()

        state = await call("rename", id=hdmi["id"], name="  Écran   du bureau ")
        assert next(m for m in state["monitors"] if m["id"] == hdmi["id"])["name"] == "Écran du bureau"
        assert manager.settings("displays")["names"] == [f"{hdmi['id']}=Écran du bureau"]
        state = await call("rename", id=hdmi["id"], name="")
        assert next(m for m in state["monitors"] if m["id"] == hdmi["id"])["name"] == "HDMI-1"

        await manager.set_enabled("displays", False)  # le gamma réduit est annulé
        assert log.read_text().splitlines()[-1] == "xrandr --output eDP-1 --brightness 1.00"

        log.write_text("")
        await manager.set_enabled("displays", True)  # … et remis au retour de la fonction
        await call("status")
        assert "xrandr --output eDP-1 --brightness 0.30" in log.read_text()
        await manager.stop()

    asyncio.run(scenario())


def test_wayland_without_ddcutil_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    wlr = bin_dir / "wlr-randr"
    wlr.write_text("#!/bin/sh\necho '[{\"name\": \"DP-1\", \"enabled\": true}]'\n")
    wlr.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setattr(displays_module, "backlight_level", lambda _t: -1.0)
    sway = Environment(Desktop.SWAY, Family.WLROOTS, SessionType.WAYLAND)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), sway)
        manager.discover()
        await manager.set_enabled("displays", True)
        state = await manager.call_action("displays", "status", {})
        assert state["monitors"][0]["method"] == "none" and state["ddcutil"] is False
        from saturn.errors import ActionError
        with pytest.raises(ActionError, match="ddcutil"):
            await manager.call_action("displays", "set", {"id": "DP-1", "value": 0.5})
        await manager.stop()

    asyncio.run(scenario())
