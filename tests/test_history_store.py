"""history.json is parsed once and reused until the file changes; a no-op delete writes nothing.

Each saved analysis carries its full report (~46 KB), so at the 30-item cap the file is ~2 MB
and re-parsing it on every list/detail request blocked the event loop for ~15 ms.
"""

import copy
import json
from pathlib import Path

import pytest
import server

from conftest import ROOT, SAMPLE_HISTORY

# Three analyses the app produced, shipped as the deployment's seed history.
SEED_HISTORY = json.loads(
    (ROOT / "football_agent" / "data" / "history.json").read_text(encoding="utf-8")
)


class ReadCountingPath(type(Path())):
    """The real history path, counting full-file reads."""

    reads = 0

    def read_text(self, *args, **kwargs):
        type(self).reads += 1
        return super().read_text(*args, **kwargs)


def _write(path, items):
    path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def history(monkeypatch, history_file):
    path = ReadCountingPath(history_file)
    ReadCountingPath.reads = 0
    monkeypatch.setattr(server, "HISTORY_PATH", path)
    return path


@pytest.fixture
def mirrored(monkeypatch):
    """Paths handed to the object-storage mirror."""
    calls = []
    monkeypatch.setattr(server, "persist_history_async", calls.append)
    return calls


async def _summary_ids(client):
    data = await (await client.get("/api/history?summary=1")).json()
    return [x["id"] for x in data["items"]]


async def test_history_file_is_parsed_once_until_it_changes(client, history):
    _write(history, SEED_HISTORY)
    ReadCountingPath.reads = 0
    ids = [x["id"] for x in SEED_HISTORY]

    for _ in range(3):
        assert await _summary_ids(client) == ids
    for item_id in ids[:2]:
        assert (await client.get(f"/api/history/{item_id}")).status == 200
    assert ReadCountingPath.reads == 1

    # Rewritten outside the request path (state_sync's restore, or by hand): served fresh.
    _write(history, SEED_HISTORY[:2])
    assert await _summary_ids(client) == ids[:2]
    assert ReadCountingPath.reads == 2

    history.unlink()
    assert await _summary_ids(client) == []


async def test_saved_analysis_is_listed_without_rereading_the_file(
    client, history, mirrored
):
    _write(history, SEED_HISTORY)
    await _summary_ids(client)
    reads_after_first_list = ReadCountingPath.reads

    record = copy.deepcopy(SEED_HISTORY[0])
    record["id"] = "f3a9c2d1"
    record["created_at"] = "19.12.2026 14:05"
    server.save_history_item(record)

    assert await _summary_ids(client) == ["f3a9c2d1"] + [x["id"] for x in SEED_HISTORY]
    assert ReadCountingPath.reads == reads_after_first_list
    assert mirrored == [history]
    on_disk = json.loads(history.read_text(encoding="utf-8"))
    assert [x["id"] for x in on_disk] == ["f3a9c2d1"] + [x["id"] for x in SEED_HISTORY]


async def test_full_history_list_leaves_stored_items_untouched(client, history):
    # SAMPLE_HISTORY keeps its crests outside match_meta; the full list copies them in.
    assert "home_logo" not in SAMPLE_HISTORY[0]["match_meta"]
    listed = await (await client.get("/api/history")).json()
    assert (
        listed["items"][0]["match_meta"]["home_logo"] == SAMPLE_HISTORY[0]["home_logo"]
    )

    detail = await (await client.get("/api/history/abc12345")).json()
    assert detail["item"]["match_meta"] == SAMPLE_HISTORY[0]["match_meta"]


async def test_deleting_an_unknown_id_writes_and_mirrors_nothing(
    client, history, mirrored
):
    before = (history.read_bytes(), history.stat().st_mtime_ns)

    resp = await client.delete("/api/history/does-not-exist")

    assert await resp.json() == {"ok": True, "deleted": False}
    assert (history.read_bytes(), history.stat().st_mtime_ns) == before
    assert mirrored == []


async def test_deleting_a_known_id_removes_and_mirrors_it(client, history, mirrored):
    resp = await client.delete("/api/history/abc12345")

    assert await resp.json() == {"ok": True, "deleted": True}
    assert await _summary_ids(client) == []
    assert mirrored == [history]
