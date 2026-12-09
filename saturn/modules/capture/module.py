from __future__ import annotations

import asyncio
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from gi.repository import Gio, GLib

from saturn import dbus_async, paths
from saturn.desktop import Family
from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.ui_link import open_window, ui_present
from saturn.modules.capture import ocr
from saturn.modules.clipboard.backends import SHELL_BUS_NAME, _feed
from saturn.modules.color_picker.copier import copy_text

MODES = {"area", "window", "screen", "text"}
#: L'extension accuse réception aussitôt ; sinon elle est trop ancienne et le portail prend le relais.
ACK_TIMEOUT = 1.5
#: Temps laissé pour choisir une zone.
TAKE_TIMEOUT = 180.0
MAX_IMAGE = 60 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n"


class CaptureCancelled(Exception):
    pass


class CaptureModule(Module):
    """L'image est prise par l'extension GNOME, par l'interface Qt sous X11, ou par le portail du bureau."""

    async def start(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._ack = asyncio.Event()
        self._answer: asyncio.Future[dict[str, Any]] | None = None
        self._token = ""
        self._folder = Path(os.environ.get("XDG_RUNTIME_DIR") or paths.cache_dir()) / "saturn"
        self._opened: dict[int, str] = {}
        #: Image déjà rangée par le portail : inutile de l'enregistrer une seconde fois.
        self._portal_file = ""
        self._last: Path | None = None
        self._subscription = 0
        self._bus: Gio.DBusConnection | None = None
        self._ocr_ready()

    def _ocr_ready(self) -> bool:
        """Tesseract présent ? L'avertissement suit une installation faite pendant que Saturn tourne."""
        ready = ocr.available()
        self.ctx.set_notice("" if ready else f"Lire le texte à l'écran demande Tesseract (paquet {ocr.PACKAGE}).")
        return ready

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        if self._subscription and self._bus is not None:
            self._bus.signal_unsubscribe(self._subscription)

    # -- actions ------------------------------------------------------------------------

    @action()
    def area(self, _params: dict[str, Any]) -> dict[str, Any]:
        return self._begin("area")

    @action()
    def window(self, _params: dict[str, Any]) -> dict[str, Any]:
        return self._begin("window")

    @action()
    def screen(self, _params: dict[str, Any]) -> dict[str, Any]:
        return self._begin("screen")

    @action()
    def text(self, _params: dict[str, Any]) -> dict[str, Any]:
        """Lit le texte d'une zone et le copie."""
        if not self._ocr_ready():
            raise ActionError(f"Tesseract n'est pas installé (paquet {ocr.PACKAGE})")
        return self._begin("text")

    @action()
    async def edit(self, params: dict[str, Any]) -> dict[str, Any]:
        """Ouvre l'éditeur (annoter, recadrer, flouter, épingler) sur une image ou la dernière capture."""
        path = Path(str(params.get("path") or self._last or ""))
        if not str(path) or not path.is_file():
            raise ActionError("Aucune capture à annoter : faites-en une d'abord")
        if not await open_window("editor", str(path)):
            raise ActionError("Interface de Saturn introuvable")
        return {"opened": str(path)}

    @action()
    def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"busy": self._busy, "ocr": self._ocr_ready(), "folder": str(self._target_folder())}

    @action()
    def ack(self, params: dict[str, Any]) -> dict[str, Any]:
        """L'extension a pris la demande en charge."""
        if params.get("token") == self._token:
            self._ack.set()
        return {}

    @action()
    def taken(self, params: dict[str, Any]) -> dict[str, Any]:
        """Compte rendu de l'extension : ``status`` ok, cancelled ou error."""
        if params.get("token") == self._token and self._answer is not None and not self._answer.done():
            self._answer.set_result(dict(params))
        return {}

    # -- déroulement ----------------------------------------------------------------------

    @property
    def _busy(self) -> bool:
        return self._task is not None and not self._task.done()

    def _begin(self, mode: str) -> dict[str, Any]:
        if self._busy:
            return {"started": False}
        self._task = asyncio.get_running_loop().create_task(self._run(mode))
        return {"started": True}

    async def _run(self, mode: str) -> None:
        image: Path | None = None
        try:
            image = await self._take("area" if mode == "text" else mode)
            if mode == "text":
                await self._read_text(image)
            else:
                await self._keep(image)
        except CaptureCancelled:
            self.ctx.emit("captured", {"status": "cancelled"})
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.ctx.log.warning("Capture : %s", exc)
            self._fail(str(exc) or "Capture impossible")
        finally:
            if image is not None:
                image.unlink(missing_ok=True)

    def _fail(self, message: str) -> None:
        self.ctx.emit("captured", {"status": "error", "message": message})

    async def _take(self, mode: str) -> Path:
        """Fichier temporaire, à effacer par l'appelant."""
        self._portal_file = ""
        env = self.ctx.env
        paths.ensure_dir(self._folder)
        if env.is_wayland and env.family is Family.GNOME and await self._shell_present():
            by = "shell"
        elif env.is_x11 and await ui_present():
            by = "ui"  # X11 laisse toute appli lire l'écran : pas besoin de portail
        else:
            by = ""
        if by:
            target = self._folder / f"capture-{uuid.uuid4().hex}.png"
            self._token = uuid.uuid4().hex
            self._ack.clear()
            self._answer = asyncio.get_running_loop().create_future()
            self.ctx.emit("capture-request", {
                "mode": mode, "path": str(target), "token": self._token, "by": by,
                "copy": by == "shell" and mode != "text" and bool(self.ctx.setting("copy")),
            })
            try:
                await asyncio.wait_for(self._ack.wait(), ACK_TIMEOUT)
            except TimeoutError:
                self.ctx.log.info("Pas de réponse pour capturer (%s) : passage par le portail", by)
            else:
                try:
                    return await self._from_shell(target)
                except BaseException:
                    target.unlink(missing_ok=True)  # image incomplète
                    raise
        return await self._portal()

    async def _from_shell(self, target: Path) -> Path:
        assert self._answer is not None
        try:
            answer = await asyncio.wait_for(self._answer, TAKE_TIMEOUT)
        except TimeoutError:
            raise CaptureCancelled from None
        if answer.get("status") == "cancelled":
            raise CaptureCancelled
        if answer.get("status") != "ok":
            raise RuntimeError(str(answer.get("message") or "Capture impossible"))
        return self._checked(target)

    def _checked(self, path: Path) -> Path:
        with open(path, "rb") as file:
            if file.read(8) != PNG or path.stat().st_size > MAX_IMAGE:
                raise RuntimeError("Image illisible")
        return path

    async def _portal(self) -> Path:
        bus = await dbus_async.get_bus(Gio.BusType.SESSION)
        token = dbus_async.portal_token()
        handle = f"/org/freedesktop/portal/desktop/request/{bus.get_unique_name()[1:].replace('.', '_')}/{token}"
        answer: asyncio.Future[tuple[int, dict[str, Any]]] = asyncio.get_running_loop().create_future()

        def responded(_c: Any, _s: Any, _p: Any, _i: Any, _m: Any, params: GLib.Variant) -> None:
            if not answer.done():
                answer.set_result(params.unpack())

        subscription = bus.signal_subscribe("org.freedesktop.portal.Desktop", "org.freedesktop.portal.Request", "Response",
                                            handle, None, Gio.DBusSignalFlags.NONE, responded)
        try:
            await dbus_async.call(
                bus, "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Screenshot",
                "Screenshot", GLib.Variant("(sa{sv})", ("", {"handle_token": GLib.Variant("s", token),
                                                             "interactive": GLib.Variant("b", True)})), auto_start=True)
            code, results = await asyncio.wait_for(answer, TAKE_TIMEOUT)
        except TimeoutError:
            raise CaptureCancelled from None
        except GLib.Error as exc:
            Gio.DBusError.strip_remote_error(exc)
            raise RuntimeError(f"Ce bureau ne sait pas capturer l'écran : {exc.message}") from exc
        finally:
            bus.signal_unsubscribe(subscription)
        if code != 0:
            raise CaptureCancelled
        parts = urlsplit(str(results.get("uri", "")))
        source = Path(unquote(parts.path))
        if parts.scheme != "file" or not source.is_file():
            raise RuntimeError("Le bureau n'a rendu aucune image")
        # On travaille sur une copie : le fichier du portail, dans les images de
        # l'utilisateur, n'est jamais effacé.
        target = self._folder / f"capture-{uuid.uuid4().hex}.png"
        shutil.copyfile(source, target)
        target.chmod(0o600)
        try:
            checked = self._checked(target)
        except RuntimeError:
            target.unlink(missing_ok=True)
            raise
        self._portal_file = str(source)
        return checked

    # -- suite donnée à l'image ------------------------------------------------------------------

    def _target_folder(self) -> Path:
        chosen = self.ctx.setting("folder").strip()
        if chosen:
            return Path(os.path.expanduser(chosen))
        pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or str(Path.home())
        return Path(pictures) / "Captures d'écran"

    async def _keep(self, image: Path) -> None:
        saved = self._portal_file
        if not saved and self.ctx.setting("save"):
            folder = self._target_folder()
            folder.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y-%m-%d %H-%M-%S")
            for number in range(1, 100):
                target = folder / (f"Capture du {stamp}.png" if number == 1 else f"Capture du {stamp} ({number}).png")
                try:
                    with open(target, "xb") as out, open(image, "rb") as source:
                        shutil.copyfileobj(source, out)
                    break
                except FileExistsError:
                    continue
            saved = str(target)
        copied = False
        if self.ctx.setting("copy"):
            copied = await self._copy_image(image)
        if not saved and not copied:
            raise RuntimeError("Ni copie ni enregistrement : activez-en un dans les Réglages")
        self.ctx.emit("captured", {"status": "ok", "path": saved, "copied": copied})
        self._last = Path(saved) if saved else self._cache_copy(image)
        if self.ctx.setting("editor"):
            await open_window("editor", str(self._last))
            return
        title = "Capture copiée" if copied else "Capture enregistrée"
        await self._notify(title, "Cliquez pour l'ouvrir." if saved else "", saved)

    def _cache_copy(self, image: Path) -> Path:
        """Une capture seulement copiée reste annotable : une copie privée, la dernière seulement."""
        folder = Path(GLib.get_user_cache_dir()) / "saturn" / "captures"
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        target = folder / "derniere-capture.png"
        shutil.copyfile(image, target)
        os.chmod(target, 0o600)
        return target

    async def _copy_image(self, image: Path) -> bool:
        env = self.ctx.env
        if env.is_wayland and env.family is Family.GNOME:
            return True  # l'extension l'a fait en prenant l'image
        try:
            data = await asyncio.to_thread(image.read_bytes)
            if env.is_wayland and shutil.which("wl-copy"):
                await _feed("wl-copy", "--type", "image/png", data=data)
                return True
            if env.is_x11 and shutil.which("xclip"):
                await _feed("xclip", "-selection", "clipboard", "-target", "image/png", "-in", data=data)
                return True
        except (OSError, TimeoutError) as exc:
            self.ctx.log.warning("Copie de l'image impossible : %s", exc)
        return False

    async def _read_text(self, image: Path) -> None:
        text = await ocr.read(image, self.ctx.setting("languages"), bool(self.ctx.setting("keep_lines")))
        if not text:
            self.ctx.emit("captured", {"status": "empty"})
            await self._notify("Aucun texte trouvé", "", "")
            return
        if not await copy_text(self.ctx, text):
            raise RuntimeError("Rien ne permet d'écrire le presse-papiers ici")
        self.ctx.emit("captured", {"status": "ok", "text": True, "length": len(text)})
        first = " ".join(text.split())
        await self._notify("Texte copié", first[:120] + ("…" if len(first) > 120 else ""), "")

    # -- interne ----------------------------------------------------------------------------------

    async def _notify(self, title: str, body: str, path: str) -> None:
        try:
            self._bus = bus = await dbus_async.get_bus(Gio.BusType.SESSION)
            if not self._subscription:
                self._subscription = bus.signal_subscribe(None, "org.freedesktop.Notifications", "ActionInvoked", None, None,
                                                          Gio.DBusSignalFlags.NONE, self._on_invoked)
            hints = {"image-path": GLib.Variant("s", Path(path).as_uri())} if path else {}
            reply = await dbus_async.call(
                bus, "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                GLib.Variant("(susssasa{sv}i)", ("Saturn", 0, "camera-photo-symbolic", title,
                                                 body.replace("&", "&amp;").replace("<", "&lt;"),
                                                 ["default", "Ouvrir"] if path else [], hints, -1)), auto_start=True)
            if path:
                self._opened[reply.unpack()[0]] = path
                for old in list(self._opened)[:-20]:
                    del self._opened[old]
        except GLib.Error as exc:
            self.ctx.log.debug("Notification impossible : %s", exc.message)

    def _on_invoked(self, _c: Any, _s: Any, _p: Any, _i: Any, _m: Any, params: GLib.Variant) -> None:
        path = self._opened.pop(params.unpack()[0], "")
        if path and Path(path).is_file():
            try:
                Gio.AppInfo.launch_default_for_uri(Path(path).as_uri(), None)
            except GLib.Error as exc:
                self.ctx.log.warning("%s", exc.message)

    async def _shell_present(self) -> bool:
        try:
            bus = await dbus_async.get_bus(Gio.BusType.SESSION)
            reply = await dbus_async.call(bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                          "NameHasOwner", GLib.Variant("(s)", (SHELL_BUS_NAME,)), "(b)")
        except GLib.Error:
            return False
        return bool(reply.unpack()[0])
