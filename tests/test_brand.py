"""The product is "D3VIG Football Analyzer", or "D3VIG" where a label must be short.

The name sits in places that must agree with each other: the web app manifest, the served
head (title, Open Graph, iOS home-screen title, application-name, JSON-LD), the health
endpoint, the English tab titles in i18n.js (keyed by the exact Bulgarian titles from
seo.py), the chat labels and the chat model's system prompt.
"""

import json
import re
from pathlib import Path

import seo
import static_assets

FULL_NAME = "D3VIG Football Analyzer"
SHORT_NAME = "D3VIG"

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "football_agent"
STATIC = PACKAGE / "static"

# Every spelling the old name had: Bulgarian, the uppercase sidebar label, the English UI and
# the shortened "+EV Агент" forms in headings. Feature names such as "Квантов калкулатор" stay,
# and so does the lowercase "+EV агент", which describes the assistant rather than naming it.
OLD_NAME = re.compile(
    r"Квантов[а-яё]*\s*(?:\+EV|Футболен)|КВАНТОВ\s*\+EV|QUANT\s*\+EV|Quant\s*\+EV"
    r"|\+EV\s+(?:Футболния\s+)?Агент|Football Agent|Футболен Агент"
)
TEXT_SUFFIXES = {".py", ".js", ".html", ".css", ".json", ".webmanifest", ".md"}


def _meta(html: str, attr: str, key: str) -> str | None:
    match = re.search(rf'<meta {attr}="{re.escape(key)}" content="([^"]*)"', html)
    return match.group(1) if match else None


def _json_ld(html: str) -> dict:
    return json.loads(
        re.search(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL
        ).group(1)
    )


def _english_titles() -> dict[str, str | None]:
    source = (STATIC / "i18n.js").read_text(encoding="utf-8")
    pairs = dict(
        re.findall(
            r'^\s*"((?:[^"\\]|\\.)*)":\s*"((?:[^"\\]|\\.)*)",?\s*$',
            source,
            re.MULTILINE,
        )
    )
    return {view: pairs.get(seo.document_title(view)) for view in seo.VIEW_SEO}


def _shipped_text_files() -> list[Path]:
    files = [ROOT / "README.md"]
    for path in PACKAGE.rglob("*"):
        if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
            continue
        # data/ holds saved analyses: records of past reports, not product copy.
        if {"__pycache__", ".ruff_cache", "data"} & set(
            path.relative_to(PACKAGE).parts
        ):
            continue
        files.append(path)
    return files


async def test_manifest_names_the_app_and_keeps_its_identity(client):
    manifest = json.loads(await (await client.get("/manifest.webmanifest")).text())
    assert manifest["name"] == FULL_NAME
    assert manifest["short_name"] == SHORT_NAME
    # Launchers cut longer home-screen labels; Chrome's guidance is 12 characters.
    assert len(manifest["short_name"]) <= 12
    # An unchanged id, start_url and scope make installed copies update in place
    # instead of turning into a second app.
    assert (manifest["id"], manifest["start_url"], manifest["scope"]) == (
        "/",
        "/?source=pwa",
        "/",
    )


async def test_page_head_names_the_app(client):
    html = await (await client.get("/")).text()
    assert f"<title>{FULL_NAME} — " in html
    assert _meta(html, "property", "og:site_name") == FULL_NAME
    assert _meta(html, "name", "application-name") == FULL_NAME
    # iOS labels the home-screen icon with this, so it matches the manifest's short name.
    assert _meta(html, "name", "apple-mobile-web-app-title") == SHORT_NAME
    ld = _json_ld(html)
    assert (ld["name"], ld["alternateName"]) == (FULL_NAME, SHORT_NAME)


def test_other_tab_titles_end_with_the_short_name():
    for view in seo.VIEW_SEO:
        if view != "dashboard":
            assert seo.document_title(view).endswith(f" • {SHORT_NAME}"), view


def test_english_tab_titles_follow_the_bulgarian_ones():
    titles = _english_titles()
    missing = [view for view, title in titles.items() if title is None]
    assert not missing, (
        "i18n.js keys English titles by the exact seo.py title: change both together"
    )
    assert titles["dashboard"].startswith(f"{FULL_NAME} — ")
    for view, title in titles.items():
        if view != "dashboard":
            assert title.endswith(f" • {SHORT_NAME}"), view


async def test_share_image_url_changes_with_the_image(client):
    """Link previews cache the image by URL, so the URL carries the file's content hash."""
    html = await (await client.get("/")).text()
    version = static_assets.load_asset(STATIC / "og-image.png").version
    image_url = re.compile(rf"http://[^\"]+/static/og-image\.png\?v={version}")
    assert image_url.fullmatch(_meta(html, "property", "og:image") or "")
    assert image_url.fullmatch(_meta(html, "name", "twitter:image") or "")
    assert image_url.fullmatch(_json_ld(html)["image"])
    resp = await client.get(f"/static/og-image.png?v={version}")
    assert resp.status == 200
    assert resp.headers["Cache-Control"] == static_assets.IMMUTABLE


async def test_health_names_the_service(client):
    data = await (await client.get("/api/health")).json()
    assert data["service"] == FULL_NAME


def test_chat_assistant_is_named():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    assert re.findall(r'<div class="bubble-role">([^<]*)</div>', index) == [SHORT_NAME]
    prompt = re.search(
        r'sys_prompt = f"""([^\n]*)',
        (PACKAGE / "groq_agent.py").read_text(encoding="utf-8"),
    )
    assert prompt and FULL_NAME in prompt.group(1)


def test_old_name_is_gone_from_shipped_files():
    hits = [
        f"{path.relative_to(ROOT)}:{number}: {line.strip()[:90]}"
        for path in _shipped_text_files()
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        )
        if OLD_NAME.search(line)
    ]
    assert not hits, "\n".join(hits)
