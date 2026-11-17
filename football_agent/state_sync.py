"""Durable mirroring of the analysis-history JSON to project object storage.

A published container has an ephemeral writable filesystem, so ``data/history.json``
would otherwise be lost on restart, replacement or idle reclamation. Every mutation is
therefore mirrored to the platform's object storage, and the newest copy is restored once
in the background at boot (never blocking the health probe).

When the platform storage credentials are absent - local development, or a host without
object storage - the module becomes a no-op and the application keeps its original
plain-file behaviour.
"""

import asyncio
import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any, List, Optional

import httpx

logger = logging.getLogger("state_sync")

MANUS_API_URL = (os.environ.get("MANUS_API_URL") or "").rstrip("/")
MANUS_API_KEY = os.environ.get("MANUS_API_KEY") or ""
# Namespaced, non-guessable object key; the storage address is stable but not public content.
HISTORY_OBJECT_KEY = os.environ.get("HISTORY_OBJECT_KEY", "football-agent/history-4c19be.json")

_TIMEOUT = httpx.Timeout(15.0, connect=6.0)

BOOT_ID = uuid.uuid4().hex[:8]
_STARTED = time.monotonic()


def storage_enabled() -> bool:
    return bool(MANUS_API_URL and MANUS_API_KEY and HISTORY_OBJECT_KEY)


def boot_identity() -> dict:
    """Process identity, useful for telling a cold start from a live instance."""
    return {
        "boot_id": BOOT_ID,
        "uptime_s": round(time.monotonic() - _STARTED, 1),
        "history_storage": storage_enabled(),
    }


def _read_local_list(path: Path) -> Optional[List[Any]]:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, list) else None


async def _presign(client: httpx.AsyncClient, mode: str) -> str:
    resp = await client.get(
        f"{MANUS_API_URL}/v1/storage/{mode}",
        params={"path": HISTORY_OBJECT_KEY},
        headers={"Authorization": f"Bearer {MANUS_API_KEY}"},
    )
    resp.raise_for_status()
    payload = resp.json()
    url = payload.get("url")
    if not url:
        raise RuntimeError(payload.get("error") or "storage API returned no signed url")
    return url


async def _persist(path: Path) -> None:
    if not storage_enabled() or not path.exists():
        return
    try:
        payload = path.read_bytes()
        async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=True) as client:
            url = await _presign(client, "presign/put")
            resp = await client.put(
                url,
                content=payload,
                headers={"Content-Type": "application/json"},
            )
            if resp.status_code >= 300:
                logger.warning("history mirror failed: HTTP %s", resp.status_code)
    except Exception as exc:  # never break a user request over a mirror failure
        logger.warning("history mirror failed: %s", exc)


async def _restore(path: Path) -> None:
    if not storage_enabled():
        logger.info("history storage mirror disabled (no platform storage credentials)")
        return

    remote: Optional[List[Any]] = None
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=True) as client:
            url = await _presign(client, "presign/get")
            resp = await client.get(url)
            if resp.status_code == 200 and resp.content:
                parsed = json.loads(resp.content.decode("utf-8"))
                if isinstance(parsed, list):
                    remote = parsed
    except Exception as exc:
        logger.warning("history restore failed: %s", exc)
        return

    local = _read_local_list(path)
    if remote is None:
        # First boot with a bundled history: seed durable storage from the image.
        if local:
            logger.info("seeding history storage with %d local record(s)", len(local))
            await _persist(path)
        return

    if local is not None and len(local) > len(remote):
        logger.info("local history is newer (%d > %d); pushing instead of restoring", len(local), len(remote))
        await _persist(path)
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(remote, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("history restored from storage: %d record(s)", len(remote))


def _spawn(coro) -> None:
    """Run a mirror task fire-and-forget; skip when no event loop is active."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        coro.close()
        return
    task = loop.create_task(coro)
    _PENDING.add(task)
    task.add_done_callback(_PENDING.discard)


_PENDING: set = set()


def restore_history_async(path: Path) -> None:
    _spawn(_restore(path))


def persist_history_async(path: Path) -> None:
    _spawn(_persist(path))
