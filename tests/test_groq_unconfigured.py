"""Analyze and chat without a Groq key end with one readable SSE error, before any network call."""

import json

import groq_agent
import httpx
import pytest
import server

NOT_CONFIGURED = (
    "Groq ключът не е конфигуриран. Задайте GROQ_API_KEY или ключ в Настройки."
)
GROQ_KEY = "gsk_CONFIGUREDCONFIGUREDCONFIGURED77aa"


@pytest.fixture
def groq_key(monkeypatch):
    """Store the given Groq key in config.json; the previous file is restored after."""
    monkeypatch.setenv("GROQ_API_KEY", "")
    path = groq_agent.CONFIG_PATH
    before = path.read_text(encoding="utf-8") if path.exists() else None

    def write(key):
        path.write_text(
            json.dumps(
                {
                    "groq_api_key": key,
                    "apifootball_key": "",
                    "model": "openai/gpt-oss-120b",
                    "default_bankroll": 1000.0,
                    "currency": "€",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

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


def sse_events(text):
    return [
        json.loads(line[len("data: ") :])
        for block in text.split("\n\n")
        for line in block.splitlines()
        if line.startswith("data: ")
    ]


# --- HTTP ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["", "   "])
async def test_analyze_without_key_sends_only_a_clear_error(
    client, groq_key, no_network, key
):
    groq_key(key)
    server.HISTORY_PATH.unlink(missing_ok=True)

    resp = await client.post(
        "/api/analyze", json={"match": "Левски – ЦСКА", "bankroll": 1000}
    )
    body = await resp.text()

    assert resp.status == 200
    assert resp.headers["Content-Type"].startswith("text/event-stream")
    # No "Step 1" phase first: the UI must not start a workflow that cannot run.
    assert sse_events(body) == [{"type": "error", "message": NOT_CONFIGURED}]
    assert "Bearer" not in body
    assert not server.HISTORY_PATH.exists()


@pytest.mark.parametrize("key", ["", "   "])
async def test_chat_without_key_sends_only_a_clear_error(
    client, groq_key, no_network, key
):
    groq_key(key)

    resp = await client.post(
        "/api/chat",
        json={
            "messages": [{"role": "user", "content": "Кой е фаворит?"}],
            "language": "bg",
        },
    )
    body = await resp.text()

    assert resp.status == 200
    assert sse_events(body) == [{"type": "error", "message": NOT_CONFIGURED}]
    assert "Bearer" not in body


async def test_analyze_still_rejects_an_empty_match_first(client, groq_key, no_network):
    groq_key("")

    resp = await client.post("/api/analyze", json={"match": "  "})

    assert resp.status == 400


# --- Groq client --------------------------------------------------------------------


async def test_complete_json_raises_before_network(groq_key, no_network):
    groq_key("")

    with pytest.raises(groq_agent.GroqNotConfiguredError, match="GROQ_API_KEY"):
        await groq_agent.groq_client.complete_json(
            [{"role": "user", "content": "Левски – ЦСКА"}]
        )


async def test_stream_chat_raises_before_network(groq_key, no_network):
    groq_key("")

    with pytest.raises(groq_agent.GroqNotConfiguredError):
        async for _ in groq_agent.groq_client.stream_chat(
            [{"role": "user", "content": "Здравей"}]
        ):
            pass


async def test_configured_key_is_sent_trimmed(groq_key, monkeypatch):
    # Surrounding whitespace in a pasted key also makes an illegal header value.
    groq_key(f"  {GROQ_KEY}\n")
    sent = []

    class Response:
        status_code = 200
        headers = httpx.Headers({})

        def json(self):
            return {
                "choices": [{"message": {"content": '{"home_en": "Levski Sofia"}'}}]
            }

    class RecordingClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, headers=None, json=None):
            sent.append(headers)
            return Response()

    monkeypatch.setattr(groq_agent.httpx, "AsyncClient", RecordingClient)

    out = await groq_agent.groq_client.complete_json(
        [{"role": "user", "content": "Левски – ЦСКА"}]
    )

    assert out == {"home_en": "Levski Sofia"}
    assert sent[0]["Authorization"] == f"Bearer {GROQ_KEY}"
