"""fetch_fixture_deep_bundle asks for odds, predictions and live odds at the same time.

The provider is a stand-in for ApiFootballClient.get_cached. Its payloads are marked stubs:
API-Football v3 response shapes trimmed to the fields the bundle reads, for one Premier
League fixture (Brentford v Newcastle, 19.12.2026; the fixture id is made up).
"""

import asyncio

import api_football
import pytest

FIXTURE_ID = 1379142


def fixture_payload(status_short, elapsed):
    return {
        "errors": [],
        "response": [
            {
                "fixture": {
                    "id": FIXTURE_ID,
                    "referee": "Samuel Barrott",
                    "date": "2026-12-19T15:00:00+00:00",
                    "venue": {
                        "name": "Gtech Community Stadium",
                        "city": "Brentford, Middlesex",
                    },
                    "status": {"short": status_short, "elapsed": elapsed},
                },
                "league": {
                    "id": 39,
                    "name": "Premier League",
                    "country": "England",
                    "round": "Regular Season - 17",
                },
                "teams": {
                    "home": {"id": 55, "name": "Brentford"},
                    "away": {"id": 34, "name": "Newcastle"},
                },
                "goals": {"home": 1, "away": 1}
                if elapsed
                else {"home": None, "away": None},
                "events": [],
                "lineups": [],
                "statistics": [],
            }
        ],
    }


ODDS = {
    "errors": [],
    "response": [
        {
            "bookmakers": [
                {
                    "name": "Pinnacle",
                    "bets": [
                        {
                            "id": 1,
                            "name": "Match Winner",
                            "values": [
                                {"value": "Home", "odd": "2.62"},
                                {"value": "Draw", "odd": "3.55"},
                                {"value": "Away", "odd": "2.66"},
                            ],
                        }
                    ],
                }
            ]
        }
    ],
}
PREDICTIONS = {
    "errors": [],
    "response": [
        {
            "predictions": {
                "advice": "Double chance : Brentford or draw",
                "percent": {"home": "45%", "draw": "45%", "away": "10%"},
            },
            "comparison": {"total": {"home": "52.4%", "away": "47.6%"}},
            "h2h": [],
        }
    ],
}
LIVE_ODDS = {
    "errors": [],
    "response": [
        {
            "odds": [
                {
                    "name": "Fulltime Result",
                    "values": [
                        {"value": "Home", "odd": "2.40", "suspended": False},
                        {"value": "Draw", "odd": "3.10", "suspended": False},
                        {"value": "Away", "odd": "3.30", "suspended": False},
                    ],
                }
            ]
        }
    ],
}


class Provider:
    """Answers like API-Football after one network round trip; records overlap."""

    def __init__(self, status_short="NS", elapsed=None, failing=()):
        self.payloads = {
            "/fixtures": fixture_payload(status_short, elapsed),
            "/odds": ODDS,
            "/predictions": PREDICTIONS,
            "/odds/live": LIVE_ODDS,
        }
        self.failing = set(failing)
        self.calls = []
        self.in_flight = 0
        self.max_in_flight = 0

    async def get_cached(self, endpoint, params=None, ttl_sec=120, force_refresh=False):
        self.calls.append(endpoint)
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(0.02)
            if endpoint in self.failing:
                raise RuntimeError("API-Football HTTP 502: Bad Gateway")
            return self.payloads[endpoint]
        finally:
            self.in_flight -= 1


@pytest.fixture
def provider(monkeypatch):
    def install(**kwargs):
        p = Provider(**kwargs)
        monkeypatch.setattr(api_football.apifootball_client, "get_cached", p.get_cached)
        return p

    return install


async def test_prematch_odds_and_predictions_are_requested_together(provider):
    p = provider()

    bundle = await api_football.fetch_fixture_deep_bundle(FIXTURE_ID, {})

    assert p.max_in_flight == 2
    assert sorted(p.calls) == ["/fixtures", "/odds", "/predictions"]
    assert bundle["found"] is True
    assert bundle["prematch_odds"]
    assert bundle["predictions"]["advice"] == "Double chance : Brentford or draw"
    assert bundle["live_odds"] == {}


async def test_live_match_requests_all_three_together(provider):
    p = provider(status_short="2H", elapsed=57)

    bundle = await api_football.fetch_fixture_deep_bundle(FIXTURE_ID, {})

    assert p.max_in_flight == 3
    assert sorted(p.calls) == ["/fixtures", "/odds", "/odds/live", "/predictions"]
    assert bundle["live_odds"]["live_1x2"] == {"k1": 2.4, "kx": 3.1, "k2": 3.3}


async def test_failed_live_odds_still_return_the_bundle(provider):
    provider(status_short="2H", elapsed=57, failing={"/odds/live"})

    bundle = await api_football.fetch_fixture_deep_bundle(FIXTURE_ID, {})

    assert bundle["found"] is True
    assert bundle["live_odds"] == {}
    assert bundle["prematch_odds"]


async def test_failed_prematch_odds_still_fail_the_bundle(provider):
    # Unchanged contract: the caller (data_gatherer) turns this into {"found": False}.
    provider(failing={"/odds"})

    with pytest.raises(RuntimeError, match="502"):
        await api_football.fetch_fixture_deep_bundle(FIXTURE_ID, {})
