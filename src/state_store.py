"""Snapshot persistence layer: Apify Key-Value Store with local JSON fallback."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any, Protocol

from src.models import CompanySnapshot


def sanitize_store_key(domain: str) -> str:
    """Convert a domain into a valid Apify Key-Value Store record key."""
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", domain.strip().lower())
    return f"snapshot_{safe[:200]}"


class SnapshotStore(Protocol):
    """Abstract async interface for persisting per-domain baseline snapshots."""

    async def get_snapshot(self, domain: str) -> CompanySnapshot | None: ...

    async def save_snapshot(self, snapshot: CompanySnapshot) -> None: ...


class ApifyKVSnapshotStore:
    """Persists company snapshots inside a named Apify Key-Value Store."""

    def __init__(self, kv_store: Any) -> None:
        self._kv_store = kv_store

    async def get_snapshot(self, domain: str) -> CompanySnapshot | None:
        key = sanitize_store_key(domain)
        raw = await self._kv_store.get_value(key)
        if not isinstance(raw, dict):
            return None
        return CompanySnapshot.from_dict(raw)

    async def save_snapshot(self, snapshot: CompanySnapshot) -> None:
        key = sanitize_store_key(snapshot.domain)
        await self._kv_store.set_value(key, snapshot.to_dict())


class LocalJsonSnapshotStore:
    """Local JSON file fallback store for offline / local runs and testing."""

    def __init__(self, file_path: str | Path = ".saas_monitor_state.json") -> None:
        self.file_path = Path(file_path)
        self._lock = asyncio.Lock()

    def _read_all(self) -> dict[str, Any]:
        if not self.file_path.exists():
            return {}
        try:
            data = json.loads(self.file_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_all(self, data: dict[str, Any]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.file_path.with_suffix(self.file_path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(self.file_path)

    async def get_snapshot(self, domain: str) -> CompanySnapshot | None:
        async with self._lock:
            all_data = self._read_all()
            raw = all_data.get(sanitize_store_key(domain))
            if not isinstance(raw, dict):
                return None
            return CompanySnapshot.from_dict(raw)

    async def save_snapshot(self, snapshot: CompanySnapshot) -> None:
        async with self._lock:
            all_data = self._read_all()
            all_data[sanitize_store_key(snapshot.domain)] = snapshot.to_dict()
            self._write_all(all_data)


async def resolve_snapshot_store(
    *,
    actor: Any,
    store_name: str | None = "saas-monitor-snapshots",
    local_state_path: str | Path = ".saas_monitor_state.json",
    force_apify_kv: bool = False,
) -> SnapshotStore:
    """Use Apify Key-Value Store on Apify Cloud (or when forced), falling back to local JSON."""
    is_at_home = False
    try:
        is_at_home = bool(actor.is_at_home())
    except Exception:
        is_at_home = False

    if (is_at_home or force_apify_kv) and store_name:
        try:
            kv = await actor.open_key_value_store(name=store_name)
            return ApifyKVSnapshotStore(kv)
        except Exception:
            pass

    return LocalJsonSnapshotStore(local_state_path)
