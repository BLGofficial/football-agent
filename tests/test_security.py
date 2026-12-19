"""Credential endpoints: admin-token gate, no cross-origin access, minimal key disclosure."""

import json

import groq_agent
import pytest
import server
from key_mask import mask_key

ADMIN_TOKEN = "test-admin-token-7f3c9a1e"
GROQ_KEY = "gsk_9QpR2vXcL4mN8tYz1aBcDeFgHiJkLmNoPqRsTuVwXyZ0c0de"
AF_KEY = "3f9a1c7e5b2d4f6a8c0e1b3d5f7a9c2e"
ATTACKER_PAYLOAD = {
    "groq_api_key": "gsk_ATTACKERKEY0000000000",
    "model": "attacker/model",
}


@pytest.fixture
def stored_keys():
    """config.json holding realistic-length keys; the previous file is restored after."""
    path = groq_agent.CONFIG_PATH
    before = path.read_text(encoding="utf-8") if path.exists() else None
    cfg = {
        "groq_api_key": GROQ_KEY,
        "apifootball_key": AF_KEY,
        "model": "openai/gpt-oss-120b",
        "default_bankroll": 1000.0,
        "currency": "€",
    }
    path.write_text(json.dumps(cfg), encoding="utf-8")
    yield path
    if before is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(before, encoding="utf-8")


@pytest.fixture
def no_provider_calls(monkeypatch):
    """Saving a config re-tests both providers; answer locally instead of over the network."""

    async def fake_groq_test():
        return {
            "ok": True,
            "model": "openai/gpt-oss-120b",
            "masked_key": mask_key(GROQ_KEY),
        }

    async def fake_af_status():
        return {"ok": True, "masked_key": mask_key(AF_KEY), "quota": {}}

    monkeypatch.setattr(server, "test_groq_connection", fake_groq_test)
    monkeypatch.setattr(server.apifootball_client, "check_status", fake_af_status)


def stored_config(path):
    return json.loads(path.read_text(encoding="utf-8"))


# --- POST /api/config gate ----------------------------------------------------------


async def test_config_write_refused_when_no_admin_token_is_set(
    client, stored_keys, no_provider_calls, monkeypatch
):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    resp = await client.post("/api/config", json=ATTACKER_PAYLOAD)
    assert resp.status == 403
    data = await resp.json()
    assert data["ok"] is False
    assert "ADMIN_TOKEN" in data["error"]
    assert stored_config(stored_keys)["groq_api_key"] == GROQ_KEY


async def test_config_write_requires_bearer_token(
    client, stored_keys, no_provider_calls, monkeypatch
):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
    resp = await client.post("/api/config", json=ATTACKER_PAYLOAD)
    assert resp.status == 401
    assert resp.headers["WWW-Authenticate"].startswith("Bearer")
    assert stored_config(stored_keys)["groq_api_key"] == GROQ_KEY


async def test_config_write_rejects_wrong_token(
    client, stored_keys, no_provider_calls, monkeypatch
):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
    resp = await client.post(
        "/api/config",
        json=ATTACKER_PAYLOAD,
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}x"},
    )
    assert resp.status == 401
    assert stored_config(stored_keys)["model"] == "openai/gpt-oss-120b"


async def test_cross_origin_text_plain_post_cannot_overwrite_keys(
    client, stored_keys, no_provider_calls, monkeypatch
):
    # The reproduced exploit: a "simple" request skips the CORS preflight entirely.
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
    resp = await client.post(
        "/api/config",
        data=json.dumps(ATTACKER_PAYLOAD),
        headers={"Content-Type": "text/plain", "Origin": "https://evil.example"},
    )
    assert resp.status == 401
    assert stored_config(stored_keys)["groq_api_key"] == GROQ_KEY


@pytest.mark.parametrize("action", ["test", "test_apifootball"])
async def test_connection_tests_require_token(
    client, stored_keys, no_provider_calls, monkeypatch, action
):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
    resp = await client.post("/api/config", json={"action": action})
    assert resp.status == 401


async def test_config_write_with_valid_token_saves(
    client, stored_keys, no_provider_calls, monkeypatch
):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
    new_key = "gsk_NEWKEYNEWKEYNEWKEYNEWKEY4242"
    resp = await client.post(
        "/api/config",
        json={"groq_api_key": new_key, "default_bankroll": 2500},
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )
    assert resp.status == 200
    assert (await resp.json())["ok"] is True
    cfg = stored_config(stored_keys)
    assert cfg["groq_api_key"] == new_key
    assert cfg["default_bankroll"] == 2500


# --- Lock state for the Settings screen ---------------------------------------------


@pytest.mark.parametrize(
    "token, locked, unauthenticated_write",
    [(None, True, 403), ("", True, 403), (ADMIN_TOKEN, False, 401)],
    ids=["unset", "empty", "set"],
)
async def test_health_lock_flag_matches_the_config_gate(
    client,
    stored_keys,
    no_provider_calls,
    monkeypatch,
    token,
    locked,
    unauthenticated_write,
):
    if token is None:
        monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    else:
        monkeypatch.setenv("ADMIN_TOKEN", token)
    health = await (await client.get("/api/health")).json()
    assert health["settings_locked"] is locked
    # The Settings screen disables itself on this flag, so it must agree with what a save gets.
    resp = await client.post("/api/config", json=ATTACKER_PAYLOAD)
    assert resp.status == unauthenticated_write


async def test_health_never_includes_the_admin_token(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN_TOKEN)
    body = await (await client.get("/api/health")).text()
    assert ADMIN_TOKEN not in body


# --- CORS ---------------------------------------------------------------------------


async def test_preflight_grants_no_cross_origin_access(client):
    resp = await client.options(
        "/api/config",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type, authorization",
        },
    )
    assert "Access-Control-Allow-Origin" not in resp.headers


async def test_api_responses_carry_no_wildcard_cors(client):
    resp = await client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert resp.status == 200
    assert "Access-Control-Allow-Origin" not in resp.headers


# --- Key disclosure -----------------------------------------------------------------


async def test_health_reveals_only_last_four_characters(client, stored_keys):
    resp = await client.get("/api/health")
    data = await resp.json()
    assert data["masked_key"] == "…" + GROQ_KEY[-4:]
    assert data["apifootball_masked_key"] == "…" + AF_KEY[-4:]
    assert GROQ_KEY[:8] not in json.dumps(data, ensure_ascii=False)


@pytest.mark.parametrize("key", ["", "short", "12345678"])
def test_mask_key_hides_short_keys_completely(key):
    assert mask_key(key) == "****"


def test_mask_key_keeps_last_four():
    assert mask_key(GROQ_KEY) == "…" + GROQ_KEY[-4:]
