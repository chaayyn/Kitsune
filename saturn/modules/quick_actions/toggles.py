"""Réglages du bureau à bascule, avec un adaptateur par bureau."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.desktop import Desktop, Environment, Family
from saturn.modules.clipboard.backends import _run

INTERFACE = "org.gnome.desktop.interface"
NOTIFICATIONS = "org.gnome.desktop.notifications"
COLOR = "org.gnome.settings-daemon.plugins.color"


def gsettings(schema: str, key: str) -> Gio.Settings | None:
    source = Gio.SettingsSchemaSource.get_default()
    found = source.lookup(schema, True) if source else None
    return Gio.Settings.new(schema) if found is not None and found.has_key(key) else None


class Toggle:
    """Un réglage marche/arrêt. ``available`` dépend du bureau ; ``get`` peut ne rien savoir."""

    id = ""
    label = ""

    def __init__(self, env: Environment, on_change: Callable[[], None]) -> None:
        self.env = env
        self.on_change = on_change

    @property
    def available(self) -> bool:
        return False

    async def get(self) -> bool:
        return False

    async def set(self, value: bool) -> None:
        raise NotImplementedError

    async def close(self) -> None:
        pass


class _Settings(Toggle):
    """Bascule portée par une clé GSettings ; suit aussi les changements faits ailleurs."""

    schema = key = ""

    def __init__(self, env: Environment, on_change: Callable[[], None]) -> None:
        super().__init__(env, on_change)
        self.settings = gsettings(self.schema, self.key)
        if self.settings is not None:
            self._handler = self.settings.connect(f"changed::{self.key}", lambda *_: self.on_change())
            self.settings.get_value(self.key)  # sans lecture préalable, GSettings n'émet pas « changed »

    async def close(self) -> None:
        if self.settings is not None:
            self.settings.disconnect(self._handler)


def theme_variant(name: str, dark: bool, exists: Callable[[str], bool]) -> str:
    """Variante claire / sombre d'un thème GTK 3, si elle est installée (sinon le même nom)."""
    for dark_suffix, light_suffix in (("-dark", ""), ("-dark", "-light"), ("-Dark", "-Light"), ("-Dark", "")):
        source, target = (light_suffix, dark_suffix) if dark else (dark_suffix, light_suffix)
        if name.lower().endswith("-dark") and dark:
            return name
        if source and not name.endswith(source):
            continue
        candidate = (name[: -len(source)] if source else name) + target
        if candidate != name and exists(candidate):
            return candidate
    return name


def _gtk_theme_exists(name: str) -> bool:
    home = Path.home()
    roots = [home / ".themes", home / ".local/share/themes"]
    roots += [Path(d) / "themes" for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")]
    return any((root / name / "gtk-3.0").is_dir() for root in roots)


class DarkTheme(_Settings):
    id, label = "dark_theme", "Thème sombre"
    schema, key = INTERFACE, "color-scheme"

    @property
    def _kde(self) -> bool:
        return self.env.family is Family.KDE

    @property
    def available(self) -> bool:
        return shutil.which("plasma-apply-colorscheme") is not None if self._kde else self.settings is not None

    async def get(self) -> bool:
        if self._kde:
            try:
                bus = await dbus_async.get_bus(Gio.BusType.SESSION)
                reply = await dbus_async.call(
                    bus, "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                    "org.freedesktop.portal.Settings", "ReadOne",
                    GLib.Variant("(ss)", ("org.freedesktop.appearance", "color-scheme")), "(v)", auto_start=True,
                )
                return reply.unpack()[0] == 1
            except GLib.Error:
                return False
        return self.settings is not None and self.settings.get_string(self.key) == "prefer-dark"

    async def set(self, value: bool) -> None:
        if self._kde:
            await _run("plasma-apply-colorscheme", "BreezeDark" if value else "BreezeLight")
            return
        assert self.settings is not None
        self.settings.set_string(self.key, "prefer-dark" if value else "default")
        # Les applis GTK 3 suivent le nom du thème, pas color-scheme.
        current = self.settings.get_string("gtk-theme")
        variant = theme_variant(current, value, _gtk_theme_exists)
        if variant != current:
            self.settings.set_string("gtk-theme", variant)


class NightLight(_Settings):
    id, label = "night_light", "Éclairage nocturne"
    schema, key = COLOR, "night-light-enabled"

    @property
    def available(self) -> bool:
        return self.env.family is Family.GNOME and self.settings is not None

    async def get(self) -> bool:
        return self.settings is not None and self.settings.get_boolean(self.key)

    async def set(self, value: bool) -> None:
        assert self.settings is not None
        self.settings.set_boolean(self.key, value)


class DoNotDisturb(_Settings):
    id, label = "dnd", "Ne pas déranger"
    schema, key = NOTIFICATIONS, "show-banners"

    #: (programme, lire, activer, couper)
    TOOLS = (
        ("swaync-client", ("-D",), ("-dn",), ("-df",)),
        ("makoctl", ("mode",), ("mode", "-a", "do-not-disturb"), ("mode", "-r", "do-not-disturb")),
        ("dunstctl", ("is-paused",), ("set-paused", "true"), ("set-paused", "false")),
    )

    def __init__(self, env: Environment, on_change: Callable[[], None]) -> None:
        super().__init__(env, on_change)
        self._cookie = 0

    @property
    def _tool(self):
        return next((t for t in self.TOOLS if shutil.which(t[0])), None)

    @property
    def _mode(self) -> str:
        if self.env.family is Family.GNOME:
            return "gsettings" if self.settings is not None else ""
        if self.env.family is Family.KDE:
            return "kde"
        if self.env.desktop is Desktop.XFCE:
            return "xfce" if shutil.which("xfconf-query") else ""
        return "tool" if self._tool else ""

    @property
    def available(self) -> bool:
        return bool(self._mode)

    async def get(self) -> bool:
        match self._mode:
            case "gsettings":
                return not self.settings.get_boolean(self.key)
            case "kde":
                return bool(self._cookie)
            case "xfce":
                return b"true" in await _run("xfconf-query", "-c", "xfce4-notifyd", "-p", "/do-not-disturb")
            case "tool":
                name, read, *_ = self._tool
                out = await _run(name, *read)
                return b"true" in out or b"do-not-disturb" in out
        return False

    async def set(self, value: bool) -> None:
        match self._mode:
            case "gsettings":
                self.settings.set_boolean(self.key, not value)
            case "kde":
                await self._set_kde(value)
            case "xfce":
                await _run("xfconf-query", "-c", "xfce4-notifyd", "-p", "/do-not-disturb",
                           "-n", "-t", "bool", "-s", "true" if value else "false")
            case "tool":
                name, _read, on, off = self._tool
                await _run(name, *(on if value else off))

    async def _set_kde(self, value: bool) -> None:
        # Plasma lie l'inhibition à notre connexion : elle tombe si saturnd s'arrête.
        bus = await dbus_async.get_bus(Gio.BusType.SESSION)
        where = ("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications")
        if value and not self._cookie:
            reply = await dbus_async.call(bus, *where, "Inhibit",
                                          GLib.Variant("(ssa{sv})", ("saturn", "Ne pas déranger", {})), "(u)")
            self._cookie = reply.unpack()[0]
        elif not value and self._cookie:
            await dbus_async.call(bus, *where, "UnInhibit", GLib.Variant("(u)", (self._cookie,)))
            self._cookie = 0

    async def close(self) -> None:
        await super().close()
        if self._cookie:
            await self._set_kde(False)


class MicMute(Toggle):
    id, label = "mic_mute", "Couper le micro"

    @property
    def _tool(self) -> str:
        return next((t for t in ("wpctl", "pactl") if shutil.which(t)), "")

    @property
    def available(self) -> bool:
        return bool(self._tool)

    async def get(self) -> bool:
        if self._tool == "wpctl":
            return b"[MUTED]" in await _run("wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@")
        return b"yes" in await _run("env", "LC_ALL=C", "pactl", "get-source-mute", "@DEFAULT_SOURCE@")

    async def set(self, value: bool) -> None:
        flag = "1" if value else "0"
        if self._tool == "wpctl":
            await _run("wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", flag)
        else:
            await _run("pactl", "set-source-mute", "@DEFAULT_SOURCE@", flag)


TOGGLES: tuple[type[Toggle], ...] = (DarkTheme, DoNotDisturb, NightLight, MicMute)

