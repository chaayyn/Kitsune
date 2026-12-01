from __future__ import annotations

import ipaddress
import socket
import struct
import time
from pathlib import Path
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.color_picker.copier import copy_text

try:
    import fcntl
except ImportError:  # pragma: no cover - toujours là sous Linux
    fcntl = None  # type: ignore[assignment]

SIOCGIFADDR = 0x8915
#: Le nom du réseau change rarement ; inutile de le redemander à chaque mesure.
NAME_TTL = 10.0
VIRTUAL = ("docker", "br-", "veth", "virbr", "vmnet", "vboxnet", "lxc", "podman", "cni", "flannel")
VPN = ("tun", "tap", "wg", "ppp", "proton", "nordlynx", "tailscale", "zt")


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def ipv4(name: str) -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            data = fcntl.ioctl(sock.fileno(), SIOCGIFADDR, struct.pack("256s", name.encode()[:15]))
        except OSError:
            return ""
    return socket.inet_ntoa(data[20:24])


def parse_if_inet6(text: str) -> dict[str, str]:
    """Adresse IPv6 la plus utile de chaque interface : globale, sinon privée, jamais de lien."""
    found: dict[str, tuple[int, str]] = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 6:
            continue
        address = ipaddress.IPv6Address(int(fields[0], 16))
        if address.is_link_local or address.is_loopback:
            continue
        rank = 1 if address.is_private else 2
        # Une adresse temporaire (bit 0x01) protège la vie privée : c'est celle qu'on voit dehors.
        rank = rank * 2 + (int(fields[4], 16) & 1)
        if rank > found.get(fields[5], (0, ""))[0]:
            found[fields[5]] = (rank, str(address))
    return {name: value for name, (_rank, value) in found.items()}


def parse_routes(text: str) -> tuple[str, str]:
    """(interface, passerelle) de la route par défaut la moins coûteuse."""
    best: tuple[int, str, str] | None = None
    for line in text.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8 or fields[1] != "00000000" or fields[7] != "00000000" or not int(fields[3], 16) & 1:
            continue
        metric = int(fields[6])
        if best is None or metric < best[0]:
            gateway = socket.inet_ntoa(struct.pack("<I", int(fields[2], 16)))
            best = (metric, fields[0], "" if gateway == "0.0.0.0" else gateway)
    return (best[1], best[2]) if best else ("", "")


def kind_of(root: Path, name: str) -> str:
    folder = root / "sys/class/net" / name
    if name.startswith(VPN) or (folder / "tun_flags").exists():
        return "vpn"
    if (folder / "wireless").exists() or (folder / "phy80211").exists():
        return "wifi"
    if name.startswith(VIRTUAL) or (folder / "bridge").exists() or not (folder / "device").exists():
        return "virtual"
    return "ethernet"


class NetworkModule(Module):
    """Aucune tâche de fond : chaque ``status`` compare à la mesure précédente."""

    root = Path("/")  # remplaçable dans les tests
    address4 = staticmethod(ipv4)

    async def start(self) -> None:
        self._last: dict[str, tuple[float, int, int]] = {}
        self._rates: dict[str, tuple[float, float]] = {}
        self._name = ""
        self._name_at = float("-inf")

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        default, gateway = parse_routes(_read(self.root / "proc/net/route"))
        v6 = parse_if_inet6(_read(self.root / "proc/net/if_inet6"))
        now = time.monotonic()
        interfaces = []
        for folder in sorted((self.root / "sys/class/net").glob("*")):
            name = folder.name
            kind = kind_of(self.root, name)
            if name == "lo" or (kind == "virtual" and name != default and not self.ctx.setting("virtual")):
                continue
            rx = int(_read(folder / "statistics/rx_bytes") or 0)
            tx = int(_read(folder / "statistics/tx_bytes") or 0)
            down, up = self._rate(name, now, rx, tx)
            address = self.address4(name)
            state = _read(folder / "operstate")
            interfaces.append({
                "name": name, "kind": kind, "up": state == "up" or (state == "unknown" and bool(address)),
                "default": name == default, "ipv4": address, "ipv6": v6.get(name, ""),
                "down": down, "up_rate": up, "received": float(rx), "sent": float(tx),
            })
        interfaces.sort(key=lambda i: (not i["default"], not i["up"], i["name"]))
        current = next((i for i in interfaces if i["default"]), None)
        return {
            "interfaces": interfaces, "connected": current is not None, "gateway": gateway,
            "name": await self._network_name() if current else "",
            "ipv4": current["ipv4"] if current else "", "ipv6": current["ipv6"] if current else "",
            "kind": current["kind"] if current else "", "interface": default,
            "down": current["down"] if current else 0.0, "up": current["up_rate"] if current else 0.0,
        }

    @action()
    async def copy(self, params: dict[str, Any]) -> dict[str, Any]:
        """Copie une adresse affichée (``what`` : ipv4, ipv6 ou gateway)."""
        what = str(params.get("what") or "ipv4")
        if what not in {"ipv4", "ipv6", "gateway"}:
            raise ActionError("« what » : ipv4, ipv6 ou gateway")
        text = (await self.status({}))[what]
        if not text:
            raise ActionError("Pas d'adresse à copier")
        if not await copy_text(self.ctx, text):
            raise ActionError("Rien ne permet d'écrire le presse-papiers ici")
        return {"text": text}

    def _rate(self, name: str, now: float, rx: int, tx: int) -> tuple[float, float]:
        last = self._last.get(name)
        if last is not None and now - last[0] < 0.2:
            return self._rates.get(name, (0.0, 0.0))  # deux interfaces regardent en même temps
        self._last[name] = (now, rx, tx)
        if last is None or now - last[0] > 30:
            self._rates[name] = (0.0, 0.0)
        else:
            elapsed = now - last[0]
            self._rates[name] = (max(0.0, (rx - last[1]) / elapsed), max(0.0, (tx - last[2]) / elapsed))
        return self._rates[name]

    async def _network_name(self) -> str:
        """Nom de la connexion, si NetworkManager tourne déjà."""
        now = time.monotonic()
        if now - self._name_at < NAME_TTL:
            return self._name
        self._name_at = now
        service = "org.freedesktop.NetworkManager"
        try:
            bus = await dbus_async.get_bus(Gio.BusType.SYSTEM)
            path = (await self._property(bus, "/org/freedesktop/NetworkManager", service, "PrimaryConnection"))
            self._name = "" if path == "/" else str(
                await self._property(bus, path, f"{service}.Connection.Active", "Id"))
        except GLib.Error as exc:
            self.ctx.log.debug("NetworkManager : %s", exc.message)
            self._name = ""
        return self._name

    @staticmethod
    async def _property(bus: Gio.DBusConnection, path: str, interface: str, name: str) -> Any:
        reply = await dbus_async.call(bus, "org.freedesktop.NetworkManager", path, "org.freedesktop.DBus.Properties",
                                      "Get", GLib.Variant("(ss)", (interface, name)), "(v)", timeout_ms=2000)
        return reply.unpack()[0]
