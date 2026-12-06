"""Dedicated LAN ('zxxdrama') Bonjour / mDNS broadcaster, /etc/hosts resolver & network helpers."""
from __future__ import annotations

import atexit
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

from backend.config import DEFAULT_LAN_HOSTNAME, STUDIO_PORT, VITE_DEV_PORT
from backend.services.settings_service import get_local_lan_ip, load_settings

_SAFE_HOSTNAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,61}[a-z0-9]?$")


def normalize_lan_hostname(raw: str | None) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", (raw or DEFAULT_LAN_HOSTNAME).strip().lower()).strip("-")
    if not cleaned or not _SAFE_HOSTNAME_RE.match(cleaned):
        return DEFAULT_LAN_HOSTNAME
    return cleaned


def inspect_hosts_mapping(hostname: str = DEFAULT_LAN_HOSTNAME, hosts_path: Path | None = None) -> dict[str, Any]:
    """Check whether `zxxdrama` / `zxxdrama.local` is mapped in `/etc/hosts` or resolves locally."""
    label = normalize_lan_hostname(hostname)
    hpath = hosts_path or Path("/etc/hosts")
    in_etc_hosts = False
    hosts_ip = ""
    try:
        if hpath.exists():
            for raw_line in hpath.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw_line.split("#", 1)[0].strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) >= 2:
                    names = {p.lower() for p in parts[1:]}
                    if label in names or f"{label}.local" in names:
                        in_etc_hosts = True
                        hosts_ip = parts[0]
                        break
    except Exception:
        pass

    resolved_ip = ""
    if in_etc_hosts and hosts_ip:
        resolved_ip = hosts_ip
    else:
        # Fast check only if in_etc_hosts is false (guard against slow DNS timeout)
        try:
            prev_to = socket.getdefaulttimeout()
            socket.setdefaulttimeout(0.25)
            try:
                resolved_ip = socket.gethostbyname(label)
            finally:
                socket.setdefaulttimeout(prev_to)
        except Exception:
            resolved_ip = ""

    return {
        "hosts_configured": in_etc_hosts,
        "hosts_ip": hosts_ip,
        "resolves": bool(resolved_ip),
        "resolved_ip": resolved_ip,
    }


def build_lan_helper_commands(hostname: str, lan_ip: str, port: int = STUDIO_PORT) -> dict[str, str]:
    label = normalize_lan_hostname(hostname)
    effective_ip = lan_ip if lan_ip and lan_ip != "127.0.0.1" else "127.0.0.1"
    return {
        "macos_hostname_cmd": f"sudo scutil --set LocalHostName {label} && sudo scutil --set HostName {label}",
        "hosts_entry_cmd": f'echo "{effective_ip} {label} {label}.local" | sudo tee -a /etc/hosts',
        "hosts_local_one_liner": (
            f"sudo sh -c 'grep -q \"[[:space:]]{label}\\([[:space:]]\\|$\\)\" /etc/hosts "
            f"|| printf \"\\n127.0.0.1 {label} {label}.local\\n{effective_ip} {label}\\n\" >> /etc/hosts'"
        ),
        "bonjour_service_cmd": f'dns-sd -R "ZXX Drama Studio" _http._tcp local {port} path=/ studio={label}',
        "bonjour_proxy_cmd": f"dns-sd -P {label} _http._tcp local {port} {label}.local {effective_ip}",
    }


class LanMdnsBroadcaster:
    """Broadcasts `http://<lan_hostname>.local:<port>` on macOS LAN via native `dns-sd`."""

    def __init__(self) -> None:
        self._proc_service: subprocess.Popen[bytes] | None = None
        self._proc_proxy: subprocess.Popen[bytes] | None = None
        self._hostname: str = DEFAULT_LAN_HOSTNAME
        self._port: int = STUDIO_PORT
        self._lan_ip: str = "127.0.0.1"
        self._last_error: str = ""
        atexit.register(self.stop)

    def start(self, hostname: str | None = None, port: int = STUDIO_PORT, enabled: bool = True) -> dict[str, Any]:
        self.stop()
        self._hostname = normalize_lan_hostname(hostname)
        self._port = int(port)
        self._lan_ip = get_local_lan_ip()
        self._last_error = ""

        if not enabled:
            return self.status()

        if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("ZXX_DISABLE_MDNS") == "1":
            return self.status()

        dns_sd = shutil.which("dns-sd")
        if sys.platform != "darwin" or not dns_sd:
            self._last_error = "当前环境无 macOS dns-sd，已提供局域网 IP 与 hosts 配置命令"
            return self.status()

        try:
            # 1) Advertise Bonjour HTTP service "ZXX Drama Studio" on `_http._tcp`
            self._proc_service = subprocess.Popen(
                [
                    dns_sd,
                    "-R",
                    "ZXX Drama Studio",
                    "_http._tcp",
                    "local",
                    str(self._port),
                    "path=/",
                    f"studio={self._hostname}",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # 2) Advertise Bonjour proxy hostname `zxxdrama.local` -> LAN IPv4 (or loopback fallback)
            proxy_ip = self._lan_ip or "127.0.0.1"
            self._proc_proxy = subprocess.Popen(
                [
                    dns_sd,
                    "-P",
                    self._hostname,
                    "_http._tcp",
                    "local",
                    str(self._port),
                    f"{self._hostname}.local",
                    proxy_ip,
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
        port = int(srv.get("port") or self._port or STUDIO_PORT)
        lan_ip = get_local_lan_ip()
        service_alive = self._proc_service is not None and self._proc_service.poll() is None
        proxy_alive = self._proc_proxy is not None and self._proc_proxy.poll() is None
        hosts_info = inspect_hosts_mapping(host_label)
        cmds = build_lan_helper_commands(host_label, lan_ip, port)
        return {
            "lan_enabled": bool(srv.get("lan_enabled", True)),
            "listen_host": "0.0.0.0" if srv.get("lan_enabled", True) else "127.0.0.1",
            "port": port,
            "vite_port": VITE_DEV_PORT,
            "lan_hostname": host_label,
            "mdns_url": f"http://{host_label}.local:{port}",
            "short_url": f"http://{host_label}:{port}",
            "lan_ip": lan_ip,
            "lan_url": f"http://{lan_ip}:{port}",
            "local_url": f"http://127.0.0.1:{port}",
            "vite_mdns_url": f"http://{host_label}.local:{VITE_DEV_PORT}",
            "vite_short_url": f"http://{host_label}:{VITE_DEV_PORT}",
            "vite_lan_url": f"http://{lan_ip}:{VITE_DEV_PORT}",
            "bonjour_active": service_alive,
            "mdns_proxy_active": proxy_alive,
            "hosts_configured": hosts_info["hosts_configured"],
            "hosts_ip": hosts_info["hosts_ip"],
            "hostname_resolves": hosts_info["resolves"],
            "resolved_ip": hosts_info["resolved_ip"],
            "allowed_hosts": [
                host_label,
                f"{host_label}.local",
                lan_ip,
                "127.0.0.1",
                "localhost",
            ],
            "last_error": self._last_error,
            **cmds,
        }
