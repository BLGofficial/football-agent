# Квантов Футболен Агент +EV

A Bulgarian-language football betting market-analysis agent. It combines a deterministic
quantitative engine (Shin de-vigging, Dixon-Coles score projection, expected value, Kelly
staking, dutching) with a Groq LLM agent that turns the numbers into streamed Bulgarian
reports, and wraps both in an installable PWA.

The backend is a single Python 3 `aiohttp` process that serves the static frontend and its
JSON / Server-Sent-Events API. There is no separate web server and no build step.

The product language is **Bulgarian by default**. The top-bar `БГ / EN` switch persists the
user's choice in local storage and translates the navigation, controls, statuses, forms,
empty states and generated UI labels without duplicating the application. When English is
selected, chat requests also carry `language: "en"` so Groq answers in English; Bulgarian
remains the default chat/report language and all football names, odds and currency stay intact.

## Architecture

```
.
├── Dockerfile                  # production image: installs requirements, runs server.py
├── requirements.txt            # pinned runtime dependencies
├── requirements-dev.txt        # pytest + pytest-aiohttp
├── tests/                      # HTTP-level tests for caching, SEO, history and API states
└── football_agent/
    ├── server.py               # aiohttp app: routes, middleware, static/PWA serving, SSE
    ├── static_assets.py        # in-memory static files: content-hash versions, gzip, ETag/304
    ├── seo.py                  # per-view title/description/canonical, JSON-LD, robots, sitemap
    ├── image_utils.py          # crest downscaling to 128px WebP (Pillow)
    ├── groq_agent.py           # Groq client, config store, SKILL-driven analysis + chat streams
    ├── quant_engine.py         # Shin, Dixon-Coles, EV/Kelly, dutching mathematics
    ├── api_football.py         # API-Football client, quotas, caching, live fixtures
    ├── data_gatherer.py        # upcoming fixtures, team-crest resolution, web research
    ├── state_sync.py           # durable object-storage mirror for data/history.json
    ├── skill/SKILL.md          # the analysis methodology the LLM is instructed to follow
    ├── data/                   # runtime state (see Persistence)
    └── static/                 # index.html, app.js, styles.css, manifest.webmanifest, sw.js, icons/, fonts/
```

## HTTP API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Application shell (PWA); `?view=live\|calculator\|skill\|…` renders that view's title, description and canonical |
| `GET` | `/robots.txt` · `/sitemap.xml` | Crawl rules and indexable views (absolute URLs from `PUBLIC_URL`) |
| `GET` | `/static/{path}` | Static files; `?v=<hash>` URLs are served `immutable`, gzip-compressed, with ETag |
| `GET` | `/healthz` | Readiness probe: boot id, uptime, storage state |
| `GET` | `/api/health` | Service status, model, API-Football quota; keys shown as their last 4 characters only |
| `POST` | `/api/config` | Update, or test, Groq / API-Football credentials and bankroll. Requires `Authorization: Bearer $ADMIN_TOKEN`; refused (`403`) when `ADMIN_TOKEN` is unset |
| `GET` | `/api/fixtures` | Upcoming fixtures (5-minute cache) |
| `GET` | `/api/live` | Live matches (`configured: false` without a key; `502` when the provider fails) |
| `GET` | `/api/live/{fixture_id}` | Deep fixture bundle (stats, lineups, odds) |
| `GET` | `/api/logo-proxy` | Allow-listed, cached team-crest proxy (128px WebP) |
| `POST` | `/api/calculate` | Standalone quant calculation for a 1X2 market |
| `POST` | `/api/analyze` | Streaming multi-step +EV report (SSE) |
| `POST` | `/api/chat` | Streaming follow-up conversation with the agent (SSE) |
| `GET` | `/api/history` · `DELETE /api/history/{id}` | Saved analyses (most recent 30); `?summary=1` returns list fields only |
| `GET` | `/api/history/{id}` | One saved analysis with its full report |
| `GET` | `/api/skill` | The loaded SKILL.md methodology |

## Configuration

Credentials are read from the environment only. No key is stored in source control or in
the container image.

| Variable | Required | Meaning |
| --- | --- | --- |
| `GROQ_API_KEY` | yes | Groq API key for modelling and Bulgarian report generation |
| `APIFOOTBALL_KEY` | yes | API-Football.com key for live data, lineups, odds and crests |
| `GROQ_MODEL` | no | Defaults to `openai/gpt-oss-120b` |
| `ADMIN_TOKEN` | no | Long random secret that unlocks `POST /api/config` (the in-app **Настройки** key/bankroll changes). Unset: runtime changes are disabled and keys come only from the environment |
| `PORT` | no | Listen port, defaults to `8000` |
| `PUBLIC_URL` | no | Public origin (e.g. `https://example.com`) for canonical, Open Graph and sitemap URLs; defaults to the request host |
| `FOOTBALL_DATA_DIR` | no | Runtime state directory, defaults to `football_agent/data` |
| `HISTORY_OBJECT_KEY` | no | Object-storage key for the mirrored history file |
| `MANUS_API_URL`, `MANUS_API_KEY` | no | Platform object storage; without them mirroring is disabled |

`.env.example` documents the same set. On first start the server writes `data/config.json`
from these variables; the in-app **Настройки** screen can override the keys and bankroll at
runtime once `ADMIN_TOKEN` is set and entered in that screen. Generate one with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`. The API sends no CORS headers:
only the app's own origin can call it from a browser.

### A note on the previous default keys

Earlier revisions hardcoded provider keys in `groq_agent.py`, `api_football.py` and
`data/config.json`. They have been removed from the source tree and from this repository's
history (the files were never committed). Any key that was published in a hard-coded form
should be considered compromised and rotated at the provider.

## Persistence

`data/history.json`, `data/apifootball_cache.json` and `data/logos_cache/` are runtime state.

A deployed container has an ephemeral filesystem, so `history.json` is mirrored to durable
project object storage after every write and the newest copy is restored in the background
at boot (never blocking the health probe). The mirror is a no-op when storage credentials
are absent, so local development keeps the plain file behaviour. API and logo caches are
reconstructible and are deliberately not mirrored; `.gitignore` keeps them out of the
repository, while the committed `data/history.json` seeds the first deployment.

## Running locally

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export GROQ_API_KEY=... APIFOOTBALL_KEY=...
python football_agent/server.py      # http://localhost:8000
```

Tests:

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

The Inter variable font in `static/fonts/` is self-hosted under the SIL Open Font License
(`static/fonts/OFL-Inter.txt`).

## Running in Docker

```bash
docker build -t football-agent .
docker run --rm -p 8000:8000 -e GROQ_API_KEY -e APIFOOTBALL_KEY football-agent
```

## Deployment

The image is published from the `Dockerfile` at the repository root; the platform binds its
port and polls `/healthz` for readiness, and injects `GROQ_API_KEY` / `APIFOOTBALL_KEY` as
environment secrets. Streaming endpoints stay on the same process, so the deployment target
must allow long-lived responses and disable buffering for `text/event-stream` (the app sends
`X-Accel-Buffering: no`). Because the default autoscaling placement can sleep when idle, the
first request after a quiet period pays a cold start that also re-restores the history file.

## End-use notice

The tool produces probabilistic market analysis for research purposes. It does not
guarantee outcomes; stake sizes follow the configured bankroll and quarter-Kelly discipline
defined in `football_agent/skill/SKILL.md`.
