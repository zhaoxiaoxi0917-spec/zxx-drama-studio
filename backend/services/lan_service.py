"""Dedicated LAN ('zxxdrama') Bonjour / mDNS broadcaster & network discovery helpers."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from typing import Any

from backend.config import DEFAULT_LAN_HOSTNAME
from backend.services.settings_service import get_local_lan_ip, load_settings

_SAFE_HOSTNAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,61}[a-z0-9]?$")


def normalize_lan_hostname(raw: str | None) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", (raw or DEFAULT_LAN_HOSTNAME).strip().lower()).strip("-")
    if not cleaned or not _SAFE_HOSTNAME_RE.match(cleaned):
        return DEFAULT_LAN_HOSTNAME
    return cleaned


class LanMdnsBroadcaster:
    """Broadcasts `http://<lan_hostname>.local:<port>` on macOS LAN via native `dns-sd`."""

    def __init__(self) -> None:
        self._proc_service: subprocess.Popen[bytes] | None = None
        self._proc_proxy: subprocess.Popen[bytes] | None = None
        self._hostname: str = DEFAULT_LAN_HOSTNAME
        self._port: int = 8765
        self._lan_ip: str = "127.0.0.1"
        self._last_error: str = ""

    def start(self, hostname: str | None = None, port: int = 8765, enabled: bool = True) -> dict[str, Any]:
        self.stop()
        self._hostname = normalize_lan_hostname(hostname)
        self._port = int(port)
        self._lan_ip = get_local_lan_ip()
        self._last_error = ""

        if not enabled:
            return self.status()

        dns_sd = shutil.which("dns-sd")
        if sys.platform != "darwin" or not dns_sd:
            self._last_error = "当前环境无 macOS dns-sd，已提供局域网 IP 与 hosts 配置命令"
            return self.status()

        try:
            # 1) Advertise Bonjour HTTP service named `zxxdrama`
            self._proc_service = subprocess.Popen(
                [
                    dns_sd,
                    "-R",
                    self._hostname,
                    "_http._tcp",
                    "local",
                    str(self._port),
                    "path=/",
                    f"studio={self._hostname}",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # 2) Advertise proxy hostname `zxxdrama.local` -> current LAN IPv4
            if self._lan_ip and self._lan_ip != "127.0.0.1":
                self._proc_proxy = subprocess.Popen(
                    [
                        dns_sd,
                        "-P",
                        f"{self._hostname}-studio",
                        "_http._tcp",
                        "local",
                        str(self._port),
                        f"{self._hostname}.local",
                        self._lan_ip,
                        "path=/",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except Exception as exc:
            self._last_error = str(exc)

        return self.status()

    def stop(self) -> None:
        for attr in ("_proc_service", "_proc_proxy"):
            proc = getattr(self, attr, None)
            if proc is not None:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                setattr(self, attr, None)

    def status(self) -> dict[str, Any]:
        cfg = load_settings()
        srv = cfg.get("server") or {}
        host_label = normalize_lan_hostname(srv.get("lan_hostname") or self._hostname)
        port = int(srv.get("port") or self._port or 8765)
        lan_ip = get_local_lan_ip()
        service_alive = self._proc_service is not None and self._proc_service.poll() is None
        proxy_alive = self._proc_proxy is not None and self._proc_proxy.poll() is None
        return {
            "lan_enabled": bool(srv.get("lan_enabled")),
            "lan_hostname": host_label,
            "mdns_url": f"http://{host_label}.local:{port}",
            "short_url": f"http://{host_label}:{port}",
            "lan_ip": lan_ip,
            "lan_url": f"http://{lan_ip}:{port}",
            "local_url": f"http://127.0.0.1:{port}",
            "bonjour_active": service_alive,
            "mdns_proxy_active": proxy_alive,
            "last_error": self._last_error,
            "macos_hostname_cmd": f"sudo scutil --set LocalHostName {host_label} && sudo scutil --set HostName {host_label}",
            "hosts_entry_cmd": f'echo "{lan_ip} {host_label} {host_label}.local" | sudo tee -a /etc/hosts',
        }
