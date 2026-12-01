from __future__ import annotations

import ipaddress
import os
import re
import signal
from pathlib import Path
from typing import Any

from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.apps.sources import output

PROCESS = re.compile(r'\("((?:[^"\\]|\\.)*)",pid=(\d+),fd=\d+\)')
KNOWN = {22: "SSH", 25: "Courrier", 53: "DNS", 80: "Web", 139: "Partage Windows", 443: "Web sécurisé", 445: "Partage Windows",
         631: "Impression", 1716: "KDE Connect", 3000: "Serveur de développement", 3306: "MySQL", 5000: "Serveur de développement",
         5173: "Vite", 5353: "mDNS", 5432: "PostgreSQL", 6379: "Redis", 8000: "Serveur de développement", 8080: "Web",
         11434: "Ollama", 27017: "MongoDB"}


def parse_ss(text: str) -> list[dict[str, Any]]:
    """Sortie de ``ss -Htulnp`` : une ligne par port, ses adresses réunies."""
    merged: dict[tuple[str, int, int], dict[str, Any]] = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 6 or fields[0] not in {"tcp", "udp"}:
            continue
        address, _, port = fields[4].rpartition(":")
        if not port.isdigit():
            continue
        address = address.strip("[]").partition("%")[0]
        match = PROCESS.search(line)
        name, pid = (match[1], int(match[2])) if match else ("", 0)
        entry = merged.setdefault((fields[0], int(port), pid), {
            "protocol": fields[0], "port": int(port), "pid": pid, "process": name, "addresses": [], "exposed": False,
            "service": KNOWN.get(int(port), ""),
        })
        if address not in entry["addresses"]:
            entry["addresses"].append(address)
        entry["exposed"] |= is_exposed(address)
    return sorted(merged.values(), key=lambda e: (not e["exposed"], e["port"], e["protocol"]))


def is_exposed(address: str) -> bool:
    """Joignable par une autre machine."""
    if address in {"*", "0.0.0.0", "::"}:
        return True
    try:
        return not ipaddress.ip_address(address).is_loopback
    except ValueError:
        return True


class PortsModule(Module):
    proc = Path("/proc")  # remplaçable dans les tests

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        flags = "-Htulnp" if self.ctx.setting("udp") else "-Htlnp"
        text = await output("ss", flags)
        if flags == "-Htlnp":  # sans -u, ss n'écrit pas la colonne du protocole
            text = "\n".join(f"tcp {line}" for line in text.splitlines())
        ports = parse_ss(text)
        for entry in ports:
            entry["mine"] = entry["pid"] > 0 and self._owner(entry["pid"]) == os.getuid()
        return {"ports": ports, "exposed": sum(entry["exposed"] for entry in ports)}

    @action()
    async def stop_process(self, params: dict[str, Any]) -> dict[str, Any]:
        """Demande à un programme de l'utilisateur de se fermer (SIGTERM), après confirmation."""
        pid, port = params.get("pid"), params.get("port")
        if isinstance(pid, float) and pid.is_integer():
            pid = int(pid)
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1 or pid == os.getpid():
            raise ActionError("Programme inconnu")
        if params.get("confirm") is not True:
            raise ActionError("Confirmation requise")
        # Relu au dernier moment : le numéro a pu servir à un autre programme depuis l'affichage.
        entry = next((e for e in (await self.status({}))["ports"] if e["pid"] == pid and e["port"] == port), None)
        if entry is None:
            raise ActionError("Ce programme n'écoute plus sur ce port")
        if not entry["mine"]:
            raise ActionError("Ce programme n'est pas à vous")
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as exc:
            raise ActionError(f"Arrêt impossible : {exc.strerror}") from exc
        return {"stopped": True}

    def _owner(self, pid: int) -> int:
        try:
            return (self.proc / str(pid)).stat().st_uid
        except OSError:
            return -1
