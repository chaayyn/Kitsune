from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.desktop import Family
from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.clipboard.backends import SHELL_BUS_NAME, _feed, _run
from saturn.modules.clipboard.content import TEXT_MIMES
from saturn.modules.paste_plain import images
from saturn.notify import notify

#: Au-delà, on ne tape plus le texte touche par touche (wtype) : on le colle.
MAX_TYPED = 500
#: Taille maximale d'un texte donné à coller.
MAX_TEXT = 20000
#: L'historique ignore nos écritures pendant ce temps.
PAUSE_SECONDS = 6
HELPER_TIMEOUT = 15.0
#: L'extension peut attendre la fin du raccourci et une appli lente, mais pas plus.
SHELL_TIMEOUT = 15.0


async def start_helper(*args: str, data: bytes | None = None) -> tuple[subprocess.Popen[bytes], dict[str, Any]]:
    """Lance le processus X11. Il survit à sa réponse, et même au démon : c'est lui qui
    sert le presse-papiers de l'utilisateur (asyncio, lui, tuerait ses sous-processus)."""
    env = dict(os.environ, GDK_BACKEND="x11")
    root = str(Path(__file__).resolve().parents[3])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [root, env.get("PYTHONPATH")]))
    process = subprocess.Popen(
        [sys.executable, "-m", "saturn.modules.paste_plain.x11_helper", *args],
        stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
    )

    def exchange() -> bytes:
        assert process.stdout is not None
        if process.stdin is not None:
            process.stdin.write(data or b"")
            process.stdin.close()
        line = process.stdout.readline()
        process.stdout.close()
        return line

    try:
        return process, json.loads(await asyncio.wait_for(asyncio.to_thread(exchange), HELPER_TIMEOUT))
    except (TimeoutError, ValueError, OSError) as exc:
        process.kill()
        raise RuntimeError("le processus X11 n'a pas répondu") from exc


class PastePlainModule(Module):
    """Le collage passe par l'extension (GNOME Wayland), un processus Gtk (X11) ou
    wl-clipboard avec wtype / ydotool (autres Wayland)."""

    async def start(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._helper: subprocess.Popen[bytes] | None = None
        self._answered = asyncio.Event()

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        # Le processus X11 garde le presse-papiers de l'utilisateur : on le laisse vivre,
        # il s'arrête de lui-même à la prochaine copie.

    # -- actions ------------------------------------------------------------------------

    @action()
    async def paste(self, params: dict[str, Any]) -> dict[str, Any]:
        """Rend la main tout de suite ; le résultat arrive par l'évènement ``pasted``.

        ``text`` : colle ce texte (un extrait) au lieu du presse-papiers, qui est remis ensuite.
        """
        text = params.get("text")
        if text is not None and (not isinstance(text, str) or not text or len(text) > MAX_TEXT):
            raise ActionError("« text » : texte vide ou trop long")
        if self._task is not None and not self._task.done():
            return {"started": False}
        env = self.ctx.env
        if env.is_wayland and env.family is Family.GNOME:
            if not await self._shell_present():
                raise ActionError("L'extension GNOME de Saturn est nécessaire pour coller en texte brut")
            await self._pause_history()
            self._answered.clear()
            self.ctx.emit("paste-request", {
                "delay": int(self.ctx.setting("restore_delay")),
                "terminals": list(self.ctx.setting("terminals")),
                **({"text": text} if text is not None else {}),
            })
            self._task = asyncio.get_running_loop().create_task(self._await_shell())
            return {"started": True}
        self._task = asyncio.get_running_loop().create_task(self._paste_here(text))
        return {"started": True}

    @action()
    async def restore(self, params: dict[str, Any]) -> dict[str, Any]:
        """Remet un presse-papiers à plusieurs formats (appelée par l'extension GNOME)."""
        formats = params.get("formats")
        if not isinstance(formats, dict) or not formats:
            raise ActionError("Paramètre « formats » (type → données) requis")
        payload = {str(mime): base64.b64encode(bytes(data)).decode() for mime, data in formats.items()}
        try:
            self._helper, result = await start_helper("own", data=json.dumps(payload).encode())
        except (RuntimeError, OSError) as exc:
            raise ActionError(f"Restauration impossible : {exc}") from exc
        if result.get("status") != "ok":
            raise ActionError(str(result.get("message", "Restauration impossible")))
        return {"restored": True}

    @action()
    async def finished(self, params: dict[str, Any]) -> dict[str, Any]:
        """Compte rendu de l'extension GNOME."""
        self._answered.set()
        self._emit_result(
            str(params.get("status", "error")), bool(params.get("restored", False)), str(params.get("message", ""))
        )
        return {}

    @action()
    async def save_image(self, params: dict[str, Any]) -> dict[str, Any]:
        """Enregistre l'image copiée en PNG. Sous GNOME, l'extension lit le presse-papiers et
        rappelle cette action avec ``data`` ; ailleurs, wl-paste ou xclip."""
        data = params.get("data")
        env = self.ctx.env
        if data is None and env.is_wayland and env.family is Family.GNOME:
            if not await self._shell_present():
                raise ActionError("L'extension GNOME de Saturn est nécessaire pour lire l'image copiée")
            self.ctx.emit("read-image", {})
            return {"started": True}
        if data is None:
            try:
                data = await images.read_clipboard_image(str(env.session))
            except (RuntimeError, OSError) as exc:
                raise ActionError(f"Presse-papiers illisible : {exc}") from exc
        if not data:
            await notify("Aucune image copiée", "Copiez une image, puis recommencez.", "image-missing-symbolic")
            return {"saved": False}
        try:
            png = await asyncio.to_thread(images.to_png, bytes(data))
            path = await asyncio.to_thread(images.save_png, png, images.folder_from(self.ctx.setting("image_folder")))
        except (ValueError, OSError) as exc:
            raise ActionError(f"Image non enregistrée : {exc}") from exc
        await notify("Image enregistrée", f"{path.name}\n{path.parent}", "image-x-generic-symbolic")
        self.ctx.emit("image-saved", {"path": str(path)})
        return {"saved": True, "path": str(path)}

    async def _await_shell(self) -> None:
        try:
            await asyncio.wait_for(self._answered.wait(), SHELL_TIMEOUT)
        except TimeoutError:
            self._emit_result(
                "error", False, "L'extension GNOME n'a pas répondu : déconnectez-vous puis reconnectez-vous."
            )

    # -- X11 et Wayland hors GNOME ----------------------------------------------------------

    async def _paste_here(self, text: str | None = None) -> None:
        try:
            await self._pause_history()
            if self.ctx.env.is_x11:
                await self._paste_x11(text)
            else:
                await self._paste_wayland(text)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.ctx.log.warning("Collage en texte brut impossible : %s", exc)
            self._emit_result("error", False, f"Collage impossible : {exc}")

    async def _paste_x11(self, text: str | None) -> None:
        args = ["paste", "--delay", str(int(self.ctx.setting("restore_delay")) / 1000)]
        for name in self.ctx.setting("terminals"):
            args += ["--terminal", name]
        if text is not None:
            # Par l'entrée standard : une ligne de commande se voit dans la liste des processus.
            self._helper, result = await start_helper(*args, "--stdin", data=text.encode())
        else:
            self._helper, result = await start_helper(*args)
        self._emit_result(
            str(result.get("status")), bool(result.get("restored", False)), str(result.get("message", ""))
        )

    async def _paste_wayland(self, given: str | None) -> None:
        if given is not None:
            await self._insert_wayland(given)
            return
        mimes = (await _run("wl-paste", "--list-types")).decode(errors="replace").split()
        mime = next((m for m in TEXT_MIMES if m in mimes), None)
        if mime is None:
            self._emit_result("empty", False, "Aucun texte à coller")
            return
        text = (await _run("wl-paste", "--no-newline", "--type", mime)).decode(errors="replace")
        rich = any(m.startswith(("text/html", "text/rtf", "application/", "image/")) for m in mimes)
        wtype = shutil.which("wtype") is not None and self.ctx.env.family is Family.WLROOTS

        # Une ligne courte : on la tape, sans toucher au presse-papiers.
        if rich and wtype and "\n" not in text and len(text) <= MAX_TYPED:
            await _feed("wtype", "-", data=text.encode())
            self._emit_result("ok", True)
            return
        if rich:
            await _feed("wl-copy", "--type", "text/plain;charset=utf-8", data=text.encode())
            await asyncio.sleep(0.05)
        # wl-copy n'offre qu'un format à la fois : après un collage « riche », la mise en
        # forme d'origine ne peut pas être remise ici. On le dit au lieu de le cacher.
        restored = not rich
        message = "" if restored else "Mise en forme d'origine non remise (limite de wl-clipboard)"
        if wtype:
            await _run("wtype", "-M", "ctrl", "v", "-m", "ctrl")
            self._emit_result("ok", restored, message)
        elif shutil.which("ydotool"):
            await _run("ydotool", "key", "29:1", "47:1", "47:0", "29:0")
            self._emit_result("ok", restored, message)
        else:
            self._emit_result("ready", restored, "Texte brut prêt : appuyez sur Ctrl+V")

    async def _insert_wayland(self, text: str) -> None:
        wtype = shutil.which("wtype") is not None and self.ctx.env.family is Family.WLROOTS
        if wtype and "\n" not in text and len(text) <= MAX_TYPED:
            await _feed("wtype", "-", data=text.encode())
            self._emit_result("ok", True)
            return
        await _feed("wl-copy", "--type", "text/plain;charset=utf-8", data=text.encode())
        await asyncio.sleep(0.05)
        message = "Le presse-papiers contient maintenant l'extrait (limite de wl-clipboard)"
        if wtype:
            await _run("wtype", "-M", "ctrl", "v", "-m", "ctrl")
            self._emit_result("ok", False, message)
        elif shutil.which("ydotool"):
            await _run("ydotool", "key", "29:1", "47:1", "47:0", "29:0")
            self._emit_result("ok", False, message)
        else:
            self._emit_result("ready", False, "Extrait prêt : appuyez sur Ctrl+V")

    # -- interne ------------------------------------------------------------------------

    async def _shell_present(self) -> bool:
        try:
            bus = await dbus_async.get_bus(Gio.BusType.SESSION)
            reply = await dbus_async.call(
                bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                "NameHasOwner", GLib.Variant("(s)", (SHELL_BUS_NAME,)), "(b)",
            )
        except GLib.Error:
            return False
        return bool(reply.unpack()[0])

    async def _pause_history(self) -> None:
        """L'historique ne doit garder ni le texte brut temporaire ni sa restauration."""
        if self.ctx.is_module_running("clipboard"):
            await self.ctx.call_module("clipboard", "pause", {"seconds": PAUSE_SECONDS})

    def _emit_result(self, status: str, restored: bool, message: str = "") -> None:
        self.ctx.emit("pasted", {"status": status, "restored": restored, "message": message})
