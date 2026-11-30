"""Disques amovibles via UDisks2 : lister, démonter (sans forcer), éjecter."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async

NAME = "org.freedesktop.UDisks2"
ROOT = "/org/freedesktop/UDisks2"
DRIVE = f"{NAME}.Drive"
BLOCK = f"{NAME}.Block"
FILESYSTEM = f"{NAME}.Filesystem"
ENCRYPTED = f"{NAME}.Encrypted"
SYSTEM_MOUNTS = {"/", "/boot", "/boot/efi", "/home", "/usr", "/var", "/opt", "/srv", "/tmp", "/nix"}

_OPTIONS = GLib.Variant("(a{sv})", ({"auth.no_user_interaction": GLib.Variant("b", True)},))


@dataclass
class Disk:
    path: str
    label: str
    can_power_off: bool
    ejectable: bool
    mounted: list[str] = field(default_factory=list)  # blocs à démonter
    unlocked: list[str] = field(default_factory=list)  # conteneurs chiffrés à refermer


def _mounts(filesystem: dict[str, Any] | None) -> list[str]:
    points = (filesystem or {}).get("MountPoints", [])
    return [bytes(p).rstrip(b"\0").decode(errors="replace") for p in points]


def find_disks(objects: dict[str, dict[str, dict[str, Any]]]) -> list[Disk]:
    """Disques amovibles présents, sans aucun disque qui sert au système."""
    blocks = {path: ifaces for path, ifaces in objects.items() if BLOCK in ifaces}
    disks: list[Disk] = []
    for path, ifaces in objects.items():
        drive = ifaces.get(DRIVE)
        if drive is None or not drive.get("MediaAvailable", True):
            continue
        removable = drive.get("Removable") or drive.get("MediaRemovable") or drive.get("ConnectionBus") in {"usb", "sdio"}
        if not removable:
            continue
        own = {p for p, i in blocks.items() if i[BLOCK].get("Drive") == path}
        # Volumes déchiffrés : ils s'appuient sur un bloc du disque.
        clear = {p for p, i in blocks.items() if i[BLOCK].get("CryptoBackingDevice") in own}
        related = own | clear
        points = [m for p in related for m in _mounts(blocks[p].get(FILESYSTEM))]
        if SYSTEM_MOUNTS & set(points) or any(blocks[p][BLOCK].get("HintSystem") for p in own):
            continue
        name = " ".join(part for part in (drive.get("Vendor", ""), drive.get("Model", "")) if part).strip()
        labels = [blocks[p][BLOCK].get("IdLabel") for p in sorted(related)]
        disks.append(Disk(
            path=path,
            label=next((label for label in labels if label), "") or name or "Disque amovible",
            can_power_off=bool(drive.get("CanPowerOff")),
            ejectable=bool(drive.get("Ejectable")),
            mounted=[p for p in sorted(related) if _mounts(blocks[p].get(FILESYSTEM))],
            unlocked=[blocks[p][BLOCK]["CryptoBackingDevice"] for p in sorted(clear)],
        ))
    return disks


async def list_disks() -> list[Disk]:
    bus = await dbus_async.get_bus(Gio.BusType.SYSTEM)
    reply = await dbus_async.call(
        bus, NAME, ROOT, "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None,
        "(a{oa{sa{sv}}})", auto_start=True,
    )
    return find_disks(reply.unpack()[0])


async def eject(disk: Disk) -> None:
    """Démonte puis éjecte. Un volume occupé lève une erreur et rien n'est forcé."""
    bus = await dbus_async.get_bus(Gio.BusType.SYSTEM)

    async def call(path: str, iface: str, method: str) -> None:
        await dbus_async.call(bus, NAME, path, iface, method, _OPTIONS, timeout_ms=60000)

    for block in disk.mounted:
        await call(block, FILESYSTEM, "Unmount")
    for block in disk.unlocked:
        await call(block, ENCRYPTED, "Lock")
    if disk.can_power_off:
        try:
            await call(disk.path, DRIVE, "PowerOff")
            return
        except GLib.Error:
            if not disk.ejectable:
                raise
    if disk.ejectable:
        await call(disk.path, DRIVE, "Eject")
