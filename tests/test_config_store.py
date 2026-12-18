"""config.json survives saves made without a Groq key; an unset key is reported, not crashed on."""

import json

import groq_agent
import pytest
import server

ADMIN_TOKEN = "test-admin-token-config-store"
AF_KEY = "3f9a1c7e5b2d4f6a8c0e1b3d5f7a9c2e"
ENV_GROQ_KEY = "gsk_FROMENVIRONMENTFROMENVIRONMENT9a8b"
STORED_GROQ_KEY = "gsk_STOREDINFILESTOREDINFILE1234abcd"


@pytest.fixture
def config_file():
    """Write config.json content for one test; the previous file is restored after."""
    path = groq_agent.CONFIG_PATH
    before = path.read_text(encoding="utf-8") if path.exists() else None

    def write(cfg):
        path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")

    yield write
    if before is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(before, encoding="utf-8")


@pytest.fixture
def no_network(monkeypatch):
    """Any outbound HTTP from groq_agent fails the test instead of reaching Groq."""

    class NoNetwork:
        def __init__(self, *args, **kwargs):
            raise AssertionError("unexpected network call to Groq")

    monkeypatch.setattr(groq_agent.httpx, "AsyncClient", NoNetwork)


def on_disk():
    return json.loads(groq_agent.CONFIG_PATH.read_text(encoding="utf-8"))


def saved_without_groq_key():
    return {
        "groq_api_key": "",
        "apifootball_key": AF_KEY,
        "model": "openai/gpt-oss-120b",
        "default_bankroll": 1750.0,
        "currency": "€",
    }


# --- get_config ---------------------------------------------------------------------


def test_stored_values_survive_when_groq_key_is_empty(config_file, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    config_file(saved_without_groq_key())
    cfg = groq_agent.get_config()
    assert cfg["default_bankroll"] == 1750.0
    assert cfg["apifootball_key"] == AF_KEY
    assert on_disk()["default_bankroll"] == 1750.0


def test_empty_groq_key_is_filled_from_environment(config_file, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", ENV_GROQ_KEY)
    config_file(saved_without_groq_key())
    cfg = groq_agent.get_config()
    assert cfg["groq_api_key"] == ENV_GROQ_KEY
    assert cfg["default_bankroll"] == 1750.0
    assert cfg["apifootball_key"] == AF_KEY


def test_stored_groq_key_is_not_replaced_by_environment(config_file, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", ENV_GROQ_KEY)
    config_file({**saved_without_groq_key(), "groq_api_key": STORED_GROQ_KEY})
    assert groq_agent.get_config()["groq_api_key"] == STORED_GROQ_KEY


def test_missing_file_is_created_from_environment(config_file, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", ENV_GROQ_KEY)
    groq_agent.CONFIG_PATH.unlink(missing_ok=True)
    cfg = groq_agent.get_config()
    assert cfg["groq_api_key"] == ENV_GROQ_KEY
    assert cfg["default_bankroll"] == 1000.0
    assert on_disk()["groq_api_key"] == ENV_GROQ_KEY


def test_save_without_groq_key_persists_bankroll(config_file, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    config_file({**saved_without_groq_key(), "default_bankroll": 1000.0})
    groq_agent.save_config({"default_bankroll": 2200})
    # The read that follows every save (provider tests, health) must not undo it.
    assert groq_agent.get_config()["default_bankroll"] == 2200


# --- test_groq_connection -----------------------------------------------------------


async def test_groq_test_without_key_reports_not_configured(
    config_file, monkeypatch, no_network
):
    monkeypatch.setenv("GROQ_API_KEY", "")
    config_file(saved_without_groq_key())
    res = await groq_agent.test_groq_connection()
    assert res["ok"] is False
    assert res["configured"] is False
    assert "Groq" in res["error"]


# --- POST /api/config end to end ----------------------------------------------------


async def test_settings_save_without_groq_key_succeeds(
    client, config_file, monkeypatch, no_network
):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
    monkeypatch.setenv("GROQ_API_KEY", "")
    config_file({**saved_without_groq_key(), "default_bankroll": 1000.0})

    async def fake_af_status():
        return {"ok": True, "masked_key": "…9c2e", "quota": {}}

    monkeypatch.setattr(server.apifootball_client, "check_status", fake_af_status)
    resp = await client.post(
        "/api/config",
        json={"default_bankroll": 1750},
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )
    assert resp.status == 200
    data = await resp.json()
    assert data["saved"] is True
    assert data["ok"] is False  # Groq itself is still unconfigured
    assert data["default_bankroll"] == 1750
    assert on_disk()["default_bankroll"] == 1750
    assert on_disk()["apifootball_key"] == AF_KEY
