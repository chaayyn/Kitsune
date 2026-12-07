"""Écrans : luminosité par écran et noms personnalisés.

Pour chaque écran, la meilleure méthode disponible :

- ``backlight`` : écran intégré, par systemd-logind (comme le module Luminosité) ;
- ``ddc`` : rétroéclairage de l'écran lui-même, par DDC/CI avec ddcutil ;
- ``software`` : voile noir posé par l'extension GNOME (l'écran garde sa luminosité réelle) ;
- ``gamma`` : sous X11, ``xrandr --brightness`` ;
- ``none`` : rien de propre n'existe (Wayland hors GNOME, sans ddcutil).

Rien ne tourne en fond : la liste est relue quand les écrans changent (GNOME) ou à la demande ;
ddcutil n'est lancé qu'à l'ouverture de la page et au réglage. Les niveaux logiciels et gamma
sont annulés à la désactivation.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.brightness.module import backlight_level, set_backlight
from saturn.modules.displays import sources
from saturn.modules.displays.sources import DdcDisplay, Monitor

MUTTER = "org.gnome.Mutter.DisplayConfig"
MUTTER_PATH = "/org/gnome/Mutter/DisplayConfig"
#: Un voile ou un gamma ne descend pas plus bas : il faut encore voir pour le remonter.
MIN_SOFT = 0.3
TIMEOUT = 15


async def _run(*args: str, timeout: float = TIMEOUT) -> tuple[int, str]:
    if shutil.which(args[0]) is None:
        return 127, ""
    process = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "LC_ALL": "C.UTF-8"})
    try:
        out, _ = await asyncio.wait_for(process.communicate(), timeout)
    except (TimeoutError, asyncio.CancelledError) as exc:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        return 124, ""
    return process.returncode or 0, out.decode(errors="replace")


class DisplaysModule(Module):
    async def start(self) -> None:
        self._monitors: list[Monitor] = []
        self._ddc: dict[str, DdcDisplay] = {}
        self._ddc_levels: dict[str, tuple[int, int]] = {}
        self._ddc_error = ""
        self._detected = False
        self._detecting: asyncio.Task[None] | None = None
        self._pending: dict[str, float] = {}
        self._writers: dict[str, asyncio.Task[None]] = {}
        self._emit_later: asyncio.TimerHandle | None = None
        self._saved = self.ctx.data_dir / "levels.json"
        self._soft = self._load()
        self._subscription = 0
        self._bus: Gio.DBusConnection | None = None
        self._family = str(self.ctx.env.family)
        self._session = str(self.ctx.env.session)
        # Rien n'est attendu ici : le démon démarre sans dépendre de Mutter ni de xrandr.
        self._ready = self._spawn(self._init())

    async def _init(self) -> None:
        if self._family == "gnome":
            with contextlib.suppress(GLib.Error):
                self._bus = await dbus_async.get_bus(Gio.BusType.SESSION)
                self._subscription = self._bus.signal_subscribe(
                    MUTTER, MUTTER, "MonitorsChanged", MUTTER_PATH, None, Gio.DBusSignalFlags.NONE,
                    lambda *_a: self._spawn(self._changed()))
        await self._list()
        if self._session == "x11":  # le gamma ne survit pas au redémarrage du démon : il est remis
            for monitor in self._monitors:
                if self._method(monitor) == "gamma" and self._soft.get(monitor.id, 1) < 1:
                    with contextlib.suppress(ActionError):
                        await self._gamma(monitor, self._soft[monitor.id])
        if self._monitors:
            self.ctx.emit("changed", {})

    async def _wait_ready(self) -> None:
        if not self._ready.done():
            await asyncio.wait({self._ready}, timeout=5)

    async def stop(self) -> None:
        if self._bus is not None and self._subscription:
            self._bus.signal_unsubscribe(self._subscription)
        if self._emit_later is not None:
            self._emit_later.cancel()
        for task in [self._ready, self._detecting, *self._writers.values()]:
            if task is not None:
                task.cancel()
        # Réglage système restauré : plus de gamma réduit une fois la fonction éteinte.
        for monitor in self._monitors:
            if self._method(monitor) == "gamma" and self._soft.get(monitor.id, 1) < 1:
                await self._gamma(monitor, 1.0)

    def _spawn(self, coroutine: Any) -> asyncio.Task[Any]:
        return asyncio.get_running_loop().create_task(coroutine)

    def _load(self) -> dict[str, float]:
        try:
            raw = json.loads(self._saved.read_text())
            return {str(k): max(MIN_SOFT, min(1.0, float(v))) for k, v in raw.items()}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def _save(self) -> None:
        self._saved.parent.mkdir(parents=True, exist_ok=True)
        self._saved.write_text(json.dumps({k: v for k, v in self._soft.items() if v < 1}))

    # -- liste des écrans -------------------------------------------------------------------

    async def _list(self) -> None:
        monitors: list[Monitor] = []
        if self._family == "gnome" and self._bus is not None:
            try:
                reply = await dbus_async.call(self._bus, MUTTER, MUTTER_PATH, MUTTER, "GetCurrentState", None)
                monitors = sources.parse_mutter(reply.unpack())
            except GLib.Error as exc:
                self.ctx.log.info("Liste des écrans indisponible : %s", exc.message)
        elif self._session == "x11":
            monitors = sources.parse_xrandr((await _run("xrandr", "--query"))[1])
        elif self._family == "kde":
            monitors = sources.parse_kscreen((await _run("kscreen-doctor", "-j"))[1])
        else:
            monitors = sources.parse_wlr_randr((await _run("wlr-randr", "--json"))[1])
        self._monitors = monitors

    async def _changed(self) -> None:
        before = [m.id for m in self._monitors]
        await self._list()
        if [m.id for m in self._monitors] != before:
            self._detected = False  # un écran branché : ddcutil sera relancé à la prochaine ouverture
            self.ctx.emit("changed", {})

    # -- DDC/CI -----------------------------------------------------------------------------

    def _ddc_on(self) -> bool:
        return bool(self.ctx.setting("ddc")) and shutil.which("ddcutil") is not None

    async def _detect(self) -> None:
        code, text = await _run("ddcutil", "detect", "--brief", timeout=30)
        displays = sources.parse_ddc_detect(text) if code == 0 else []
        self._ddc_error = "" if code == 0 else (
            "ddcutil n'a pas accès aux écrans : ajoutez-vous au groupe i2c, puis reconnectez-vous."
            if "permission" in text.lower() or "i2c" in text.lower() else "ddcutil a échoué")
        found: dict[str, DdcDisplay] = {}
        levels: dict[str, tuple[int, int]] = {}
        for monitor in self._monitors:
            display = sources.match_ddc(monitor, displays) if not monitor.builtin else None
            if display is None:
                continue
            code, out = await _run("ddcutil", "--bus", str(display.bus), "getvcp", "10", "--brief")
            value = sources.parse_vcp(out) if code == 0 else None
            if value is not None:  # l'écran répond : il accepte le réglage de luminosité
                found[monitor.id], levels[monitor.id] = display, value
        self._ddc, self._ddc_levels, self._detected = found, levels, True
        self.ctx.emit("changed", {})

    def _ensure_detected(self) -> None:
        if self._ddc_on() and not self._detected and (self._detecting is None or self._detecting.done()):
            self._detecting = self._spawn(self._detect())

    async def _write_ddc(self, monitor_id: str) -> None:
        """Un seul ddcutil à la fois par écran ; seule la dernière valeur demandée compte."""
        while monitor_id in self._pending:
            value = self._pending.pop(monitor_id)
            display = self._ddc.get(monitor_id)
            if display is None:
                return
            maximum = self._ddc_levels.get(monitor_id, (0, 100))[1]
            target = round(max(0.0, min(1.0, value)) * maximum)
            code, _out = await _run("ddcutil", "--bus", str(display.bus), "--noverify", "setvcp", "10", str(target))
            if code == 0:
                self._ddc_levels[monitor_id] = (target, maximum)
            else:
                self.ctx.log.warning("ddcutil setvcp a échoué (bus %s)", display.bus)
        self._writers.pop(monitor_id, None)
        self._emit_soon()

    # -- méthodes ---------------------------------------------------------------------------

    def _method(self, monitor: Monitor) -> str:
        if monitor.builtin and backlight_level("display") >= 0:
            return "backlight"
        if monitor.id in self._ddc and self._ddc_on():
            return "ddc"
        if self._family == "gnome":
            return "software"
        if self._session == "x11":
            return "gamma"
        return "none"

    def _level(self, monitor: Monitor, method: str) -> float:
        if method == "backlight":
            return backlight_level("display")
        if method == "ddc":
            current, maximum = self._ddc_levels[monitor.id]
            return self._pending.get(monitor.id, current / maximum)
        if method in ("software", "gamma"):
            return self._soft.get(monitor.id, 1.0)
        return -1.0

    async def _gamma(self, monitor: Monitor, value: float) -> None:
        code, _ = await _run("xrandr", "--output", monitor.connector, "--brightness", f"{value:.2f}")
        if code != 0:
            raise ActionError(f"xrandr a refusé de régler {monitor.connector}")

    def _names(self) -> dict[str, str]:
        names = {}
        for entry in self.ctx.setting("names"):
            key, sep, value = entry.partition("=")
            if sep and key.strip() and value.strip():
                names[key.strip()] = value.strip()
        return names

    def _find(self, monitor_id: Any) -> Monitor:
        monitor = next((m for m in self._monitors if m.id == monitor_id), None)
        if monitor is None:
            raise ActionError("Écran introuvable : il a peut-être été débranché")
        return monitor

    def _emit_soon(self) -> None:
        """Un seul évènement après une série de réglages (pas un par cran de curseur)."""
        if self._emit_later is not None:
            self._emit_later.cancel()
        self._emit_later = asyncio.get_running_loop().call_later(0.4, lambda: self.ctx.emit("changed", {}))

    # -- actions ----------------------------------------------------------------------------

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        await self._wait_ready()
        return self._status()

    def _status(self) -> dict[str, Any]:
        self._ensure_detected()
        names = self._names()
        monitors = []
        for monitor in self._monitors:
            method = self._method(monitor)
            default = monitor.label or ("Écran intégré" if monitor.builtin else monitor.connector)
            monitors.append({
                "id": monitor.id, "connector": monitor.connector, "builtin": monitor.builtin,
                "name": names.get(monitor.id, default), "default_name": default,
                "method": method, "level": self._level(monitor, method),
                "minimum": MIN_SOFT if method in ("software", "gamma") else 0.0,
            })
        detecting = self._detecting is not None and not self._detecting.done()
        return {"monitors": monitors, "ddcutil": shutil.which("ddcutil") is not None, "ddc_enabled": self._ddc_on(),
                "detecting": detecting, "ddc_error": self._ddc_error}

    @action("set")
    async def set_level(self, params: dict[str, Any]) -> dict[str, Any]:
        """``id`` et ``value`` de 0 à 1."""
        value = params.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ActionError("« value » : nombre de 0 à 1")
        await self._wait_ready()
        monitor = self._find(params.get("id"))
        method = self._method(monitor)
        value = max(0.0, min(1.0, float(value)))
        if method == "backlight":
            await set_backlight("display", value)
        elif method == "ddc":
            self._pending[monitor.id] = value
            if monitor.id not in self._writers:
                self._writers[monitor.id] = self._spawn(self._write_ddc(monitor.id))
        elif method in ("software", "gamma"):
            value = max(MIN_SOFT, value)
            if method == "gamma":
                await self._gamma(monitor, value)
            self._soft[monitor.id] = value
            self._save()
            self._emit_soon()
        else:
            raise ActionError("Cet écran ne se règle pas ici : installez ddcutil, ou utilisez les réglages du bureau")
        return self._status()

    @action()
    async def rename(self, params: dict[str, Any]) -> dict[str, Any]:
        """``id`` et ``name`` (vide : nom d'origine)."""
        await self._wait_ready()
        monitor = self._find(params.get("id"))
        name = " ".join(str(params.get("name", "")).split())[:40]
        kept = [e for e in self.ctx.setting("names") if e.partition("=")[0].strip() != monitor.id]
        self.ctx.set_setting("names", kept + ([f"{monitor.id}={name}"] if name else []))  # annonce le changement
        return self._status()

    @action()
    async def refresh(self, _params: dict[str, Any]) -> dict[str, Any]:
        await self._list()
        self._detected = False
        self._ensure_detected()
        return self._status()

    def on_setting_changed(self, key: str, value: Any) -> None:
        if key == "ddc":
            self._detected = False
        self.ctx.emit("changed", {})
