"""Test bootstrap: point runtime state at a temp dir before the app modules import.

server.py and its siblings resolve FOOTBALL_DATA_DIR and provider keys at import
time, so the environment must be fixed before the first import.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "football_agent"

_DATA_DIR = Path(tempfile.mkdtemp(prefix="football-agent-test-"))
os.environ["FOOTBALL_DATA_DIR"] = str(_DATA_DIR)
os.environ.pop("PUBLIC_URL", None)
# Empty keys make every provider call fail fast instead of reaching the network.
os.environ["GROQ_API_KEY"] = ""
os.environ["APIFOOTBALL_KEY"] = ""
# Disable history mirroring to object storage.
os.environ.pop("MANUS_API_URL", None)
os.environ.pop("MANUS_API_KEY", None)

sys.path.insert(0, str(APP_DIR))

import server

SAMPLE_HISTORY = [
    {
        "id": "abc12345",
        "created_at": "16.11.2026 22:31",
        "match_title": "Германия – Нидерландия",
        "competition": "УЕФА Лига на нациите",
        "best_bet": "Гол/Гол – Не",
        "best_ev": 8.93,
        "home_logo": "https://a.espncdn.com/i/teamlogos/countries/500/ger.png",
        "away_logo": "https://a.espncdn.com/i/teamlogos/countries/500/ned.png",
        "match_meta": {
            "home_team_bg": "Германия",
            "away_team_bg": "Нидерландия",
            "competition_bg": "УЕФА Лига на нациите",
            "weather": {"temp_c": 9},
        },
        "quant": {
            "highlights": {
                "best_overall": {"selection": "Гол/Гол – Не", "ev_pct": 8.93}
            }
        },
        "report_markdown": "# Доклад\n" + "ред от доклада\n" * 200,
    }
]


@pytest.fixture
def history_file():
    """Seed history.json with one realistic record and restore an empty dir after."""
    server.HISTORY_PATH.write_text(
        json.dumps(SAMPLE_HISTORY, ensure_ascii=False), encoding="utf-8"
    )
    yield server.HISTORY_PATH
    server.HISTORY_PATH.unlink(missing_ok=True)


@pytest.fixture
async def client(aiohttp_client):
    return await aiohttp_client(server.create_app())


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_DATA_DIR, ignore_errors=True)
