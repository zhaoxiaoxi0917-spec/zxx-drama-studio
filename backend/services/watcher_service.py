"""Live filesystem watcher + WebSocket broadcast for seamless Antigravity IDE sync."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

from fastapi import WebSocket
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer


class ConnectionManager:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)


class _PromptEventHandler(FileSystemEventHandler):
    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        manager: ConnectionManager,
        debounce_seconds: float = 0.25,
    ) -> None:
        super().__init__()
        self._loop = loop
        self._manager = manager
        self._debounce_seconds = debounce_seconds
        self._last_sent: dict[str, float] = {}

    def _handle(self, path_str: str, event_type: str) -> None:
        p = Path(path_str)
        if p.suffix.lower() not in (".txt", ".json", ".md", ".png", ".jpg", ".jpeg", ".webp"):
            return
        if p.name.startswith("."):
            return
        # Ignore internal _workflow state/cache/dialogue bulk writes and the studio repo itself
        parts = set(p.parts)
        if {"ZXX_Drama_Studio", "zxx-drama-studio", "node_modules", "_backups", "backups"} & parts:
            return
        if "_workflow" in parts and not ({"prompts", "generated_assets", "analyses"} & parts):
            return
        if "dialogues" in parts and p.suffix.lower() == ".json":
            return
        now = time.monotonic()
        key = str(p)
        if now - self._last_sent.get(key, 0.0) < self._debounce_seconds:
            return
        self._last_sent[key] = now
        payload = {
            "type": "file_changed",
            "event": event_type,
            "path": key,
            "filename": p.name,
        }
        asyncio.run_coroutine_threadsafe(self._manager.broadcast(payload), self._loop)

    def on_modified(self, event) -> None:
        if not event.is_directory:
            self._handle(event.src_path, "modified")

    def on_created(self, event) -> None:
        if not event.is_directory:
            self._handle(event.src_path, "created")

    def on_moved(self, event) -> None:
        if not event.is_directory and getattr(event, "dest_path", None):
            self._handle(event.dest_path, "moved")


class WorkspaceWatcher:
    def __init__(self, watch_dirs: Path | list[Path], manager: ConnectionManager) -> None:
        if isinstance(watch_dirs, Path):
            self._watch_dirs = [watch_dirs]
        else:
            self._watch_dirs = list(watch_dirs)
        self._manager = manager
        self._observer: Observer | None = None
        self._handler: _PromptEventHandler | None = None
        self._watched_paths: set[str] = set()

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        if self._observer is not None:
            return
        self._handler = _PromptEventHandler(loop, self._manager)
        obs = Observer()
        for d in self._watch_dirs:
            if d.exists():
                key = str(d.resolve())
                if key not in self._watched_paths:
                    obs.schedule(self._handler, key, recursive=True)
                    self._watched_paths.add(key)
        obs.daemon = True
        obs.start()
        self._observer = obs

    def ensure_watch(self, directory: Path) -> None:
        if self._observer is None or self._handler is None or not directory.exists():
            return
        key = str(directory.resolve())
        if key not in self._watched_paths:
            self._observer.schedule(self._handler, key, recursive=True)
            self._watched_paths.add(key)

    def stop(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=2.0)
            self._observer = None
            self._watched_paths.clear()
