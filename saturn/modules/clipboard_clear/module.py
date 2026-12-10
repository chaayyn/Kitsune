from __future__ import annotations

import asyncio
import time
from typing import Any

from gi.repository import Gio

from saturn.desktop import Family
from saturn.module import Module, action
from saturn.modules.clipboard import backends
from saturn.modules.clipboard_clear.watchers import PowerWatcher

#: Après un vidage, le changement qu'il provoque n'est pas une copie.
ECHO_SECONDS = 1.0
#: Temps laissé à l'extension pour vider avant la veille.
ACK_SECONDS = 1.5
#: Temps laissé à l'extension pour s'annoncer.
HELLO_SECONDS = 3.0


class _Wl(backends.WlClipboardBackend):
    """Signale les copies sans jamais en lire le contenu."""

    async def _capture(self) -> None:
        self.on_content(None, ())  # type: ignore[arg-type]


class _X11(backends.X11Backend):
    def _on_owner_change(self, clipboard: Any, _event: Any) -> None:
        self.on_content(None, ())  # type: ignore[arg-type]


class _Shell(backends.ClipboardBackend):
    """GNOME Wayland : l'extension signale les copies et vide à notre demande.

    Elle est désactivée par GNOME pendant le verrouillage : un vidage demandé à ce
    moment-là est gardé et fait à son retour.
    """

    name = "gnome-shell"

    MISSING = ("L'extension GNOME de Saturn est nécessaire : "
               "activez « Saturn » dans l'application Extensions.")
    OUTDATED = "Extension GNOME trop ancienne : déconnectez-vous puis reconnectez-vous."

    async def start(self) -> None:
        self.present = False
        self.pending = False
        self._hello: asyncio.TimerHandle | None = None
        self.ack: asyncio.Event = asyncio.Event()
        self._watch = Gio.bus_watch_name(
            Gio.BusType.SESSION, backends.SHELL_BUS_NAME, Gio.BusNameWatcherFlags.NONE,
            self._appeared, self._vanished,
        )

    async def stop(self) -> None:
        if getattr(self, "_watch", 0):
            Gio.bus_unwatch_name(self._watch)
            self._watch = 0
        if self._hello is not None:
            self._hello.cancel()

    def _appeared(self, *_args: Any) -> None:
        self.present = True
        # Une extension restée chargée d'une version précédente tient le nom sans savoir vider.
        self._hello = asyncio.get_running_loop().call_later(
            HELLO_SECONDS, lambda: self.ctx.set_notice(self.OUTDATED)
        )
        if self.pending:
            self.pending = False
            self.ctx.emit("clear", {})

    def _vanished(self, *_args: Any) -> None:
        self.present = False
        if self._hello is not None:
            self._hello.cancel()
        self.ctx.set_notice(self.MISSING)

    def hello(self) -> None:
        if self._hello is not None:
            self._hello.cancel()
        self.ctx.set_notice("")

    async def clear(self) -> None:
        self.ack.clear()
        if not self.present:
            self.pending = True
            raise RuntimeError("extension GNOME absente, vidage fait à son retour")
        self.ctx.emit("clear", {})
        try:
            await asyncio.wait_for(self.ack.wait(), ACK_SECONDS)
        except TimeoutError:
            raise RuntimeError("l'extension GNOME n'a pas confirmé") from None


def make_backend(ctx, on_copy) -> backends.ClipboardBackend:
    if ctx.env.is_x11:
        return _X11(ctx, on_copy)
    if ctx.env.is_wayland and ctx.env.family is Family.GNOME:
        return _Shell(ctx, on_copy)
    if ctx.env.is_wayland:
        return _Wl(ctx, on_copy)
    raise RuntimeError(f"Session {ctx.env.session} non prise en charge")


class ClipboardClearModule(Module):
    """Vide le presse-papiers du système. L'historique de Saturn n'est jamais touché."""

    # Remplaçables dans les tests.
    backend_factory: Any = staticmethod(make_backend)
    watcher_factory: Any = PowerWatcher

    async def start(self) -> None:
        self._timer: asyncio.TimerHandle | None = None
        self._deadline = 0.0
        self._ignore_until = 0.0
        self._tasks: set[asyncio.Task[Any]] = set()
        self.backend = self.backend_factory(self.ctx, lambda *_a: self._copied())
        await self.backend.start()
        self.watcher = self.watcher_factory(self._locked, self._sleeping, self._spawn, self.ctx.log)
        await self.watcher.start()

    async def stop(self) -> None:
        self._cancel()
        await self.watcher.stop()
        for task in list(self._tasks):
            task.cancel()
        await self.backend.stop()

    def on_setting_changed(self, key: str, value: Any) -> None:
        if key == "delay" and self._timer is not None:
            self._copied()

    # -- actions ------------------------------------------------------------------------

    @action()
    def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"remaining": max(0.0, self._deadline - time.monotonic()) if self._timer else -1.0}

    @action()
    async def clear(self, _params: dict[str, Any]) -> dict[str, Any]:
        await self._clear("user")
        return {}

    @action()
    def hello(self, _params: dict[str, Any]) -> dict[str, Any]:
        """L'extension GNOME sait vider le presse-papiers."""
        if isinstance(self.backend, _Shell):
            self.backend.hello()
        return {}

    @action()
    def touched(self, _params: dict[str, Any]) -> dict[str, Any]:
        """L'extension GNOME signale une copie (sans son contenu)."""
        self._copied()
        return {}

    @action()
    def cleared(self, params: dict[str, Any]) -> dict[str, Any]:
        """L'extension GNOME a vidé le presse-papiers (parfois d'elle-même, au verrouillage)."""
        if isinstance(self.backend, _Shell):
            self.backend.ack.set()
            self.backend.pending = False
        if params.get("reason") == "lock":
            self._cancel()
            self.ctx.emit("cleared", {"reason": "lock"})
        return {}

    # -- cœur ---------------------------------------------------------------------------

    def _copied(self) -> None:
        if time.monotonic() < self._ignore_until:
            return
        self._cancel()
        delay = int(self.ctx.setting("delay"))
        if delay > 0:
            self._deadline = time.monotonic() + delay
            self._timer = asyncio.get_running_loop().call_later(delay, lambda: self._spawn(self._clear("delay")))

    def _cancel(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _locked(self) -> None:
        if self.ctx.setting("on_lock"):
            self._spawn(self._clear("lock"))

    async def _sleeping(self) -> None:
        if self.ctx.setting("on_sleep"):
            await self._clear("sleep")

    async def _clear(self, reason: str) -> None:
        self._cancel()
        self._ignore_until = time.monotonic() + ECHO_SECONDS
        try:
            await self.backend.clear()
        except Exception as exc:
            self.ctx.log.warning("Vidage impossible : %s", exc)
            return
        self._ignore_until = time.monotonic() + ECHO_SECONDS
        self.ctx.emit("cleared", {"reason": reason})

    def _spawn(self, coro: Any) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
