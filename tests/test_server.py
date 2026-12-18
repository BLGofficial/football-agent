"""HTTP-level contract for static delivery, SEO surfaces and lean API payloads."""

import io
import json
import re
import xml.etree.ElementTree as ET

import pytest
import server
from image_utils import shrink_crest
from PIL import Image

VERSIONED_JS = re.compile(r'/static/app\.js\?v=([0-9a-f]{10})"')


# --- Static assets: compression, versioning, caching -------------------------------


async def test_static_js_is_gzipped(client):
    resp = await client.get("/static/app.js", headers={"Accept-Encoding": "gzip"})
    assert resp.status == 200
    assert resp.headers["Content-Encoding"] == "gzip"
    assert "Accept-Encoding" in resp.headers.get("Vary", "")
    body = await resp.text()
    assert body == (server.STATIC_DIR / "app.js").read_text(encoding="utf-8")


async def test_static_without_gzip_support_is_plain(client):
    resp = await client.get(
        "/static/styles.css", headers={"Accept-Encoding": "identity"}
    )
    assert resp.status == 200
    assert "Content-Encoding" not in resp.headers
    assert resp.headers["Content-Type"].startswith("text/css")


async def test_index_links_versioned_assets_that_are_immutable(client):
    html = await (await client.get("/")).text()
    match = VERSIONED_JS.search(html)
    assert match, "index.html must reference a content-hashed app.js"
    resp = await client.get(f"/static/app.js?v={match.group(1)}")
    cache = resp.headers["Cache-Control"]
    assert "immutable" in cache and "max-age=31536000" in cache


async def test_stale_version_is_not_cached_long(client):
    resp = await client.get("/static/app.js?v=0000000000")
    assert resp.status == 200
    assert "immutable" not in resp.headers["Cache-Control"]


async def test_unversioned_asset_revalidates(client):
    resp = await client.get("/static/app.js")
    assert resp.headers["Cache-Control"] == "no-cache"


async def test_etag_round_trip_returns_304(client):
    first = await client.get("/static/styles.css")
    etag = first.headers["ETag"]
    second = await client.get("/static/styles.css", headers={"If-None-Match": etag})
    assert second.status == 304


async def test_static_path_traversal_is_rejected(client):
    resp = await client.get("/static/%2e%2e/server.py")
    assert resp.status == 404


# --- Index document and SEO ---------------------------------------------------------


async def test_index_is_gzipped_html_with_seo_metadata(client):
    resp = await client.get("/", headers={"Accept-Encoding": "gzip"})
    assert resp.status == 200
    assert resp.headers["Content-Encoding"] == "gzip"
    assert resp.headers["Cache-Control"] == "no-cache"
    html = await resp.text()
    assert html.startswith("<!DOCTYPE html>")
    origin = f"http://{resp.url.host}:{resp.url.port}"
    assert f'<link rel="canonical" href="{origin}/"' in html
    assert 'property="og:title"' in html
    assert f'property="og:image" content="{origin}/static/' in html
    assert 'name="twitter:card"' in html
    ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL)
    assert ld and json.loads(ld.group(1))["@type"] == "WebApplication"
    assert "__SEO_" not in html, "every SEO placeholder must be substituted"


async def test_index_view_query_sets_view_specific_seo(client):
    html = await (await client.get("/?view=live")).text()
    assert re.search(r'<link rel="canonical" href="[^"]+/\?view=live"', html)
    assert "<title>Мачове на живо" in html


async def test_unknown_view_falls_back_to_root_canonical(client):
    html = await (await client.get("/?view=<script>")).text()
    assert re.search(r'<link rel="canonical" href="http://[^"]+/"', html)
    assert '<script>"' not in html


async def test_public_url_overrides_request_origin(client, monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://agent.example.bg/")
    html = await (await client.get("/")).text()
    assert '<link rel="canonical" href="https://agent.example.bg/"' in html


async def test_robots_txt(client):
    resp = await client.get("/robots.txt")
    assert resp.status == 200
    assert resp.headers["Content-Type"].startswith("text/plain")
    text = await resp.text()
    assert "Disallow: /api/" in text
    assert re.search(r"^Sitemap: http://\S+/sitemap\.xml$", text, re.MULTILINE)


async def test_sitemap_xml(client):
    resp = await client.get("/sitemap.xml")
    assert resp.status == 200
    assert "xml" in resp.headers["Content-Type"]
    root = ET.fromstring(await resp.read())
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text for el in root.findall("s:url/s:loc", ns)]
    assert any(loc.endswith("/") for loc in locs)
    assert any(loc.endswith("/?view=live") for loc in locs)


# --- History payloads ---------------------------------------------------------------


async def test_history_summary_omits_heavy_fields(client, history_file):
    resp = await client.get("/api/history?summary=1")
    raw = await resp.read()
    data = json.loads(raw)
    item = data["items"][0]
    assert "report_markdown" not in item and "quant" not in item
    assert item["id"] == "abc12345"
    assert item["match_meta"]["home_team_bg"] == "Германия"
    assert "weather" not in item["match_meta"]
    assert len(raw) < 2048


async def test_history_default_stays_backward_compatible(client, history_file):
    data = await (await client.get("/api/history")).json()
    assert data["items"][0]["report_markdown"].startswith("# Доклад")


async def test_history_detail_route(client, history_file):
    ok = await client.get("/api/history/abc12345")
    assert ok.status == 200
    assert (await ok.json())["item"]["quant"]["highlights"]["best_overall"][
        "ev_pct"
    ] == 8.93
    missing = await client.get("/api/history/nope")
    assert missing.status == 404


async def test_json_keeps_cyrillic_as_utf8(client, history_file):
    raw = await (await client.get("/api/history?summary=1")).read()
    assert "Германия".encode() in raw
    assert b"\\u0413" not in raw


# --- Degraded provider state -------------------------------------------------------


async def test_live_without_key_degrades_cleanly(client):
    resp = await client.get("/api/live")
    assert resp.status == 200
    data = await resp.json()
    assert data["ok"] is False
    assert data["configured"] is False
    assert data["matches"] == []


async def test_health_reports_missing_configuration(client):
    data = await (await client.get("/api/health")).json()
    assert data["groq_configured"] is False
    assert data["apifootball_configured"] is False


# --- Crest image shrinking ---------------------------------------------------------


def _png(size: int) -> bytes:
    img = Image.new("RGBA", (size, size), (200, 30, 30, 255))
    for x in range(size):
        img.putpixel((x, x), (x % 256, 255 - x % 256, 90, 255))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_shrink_crest_outputs_small_webp():
    src = _png(500)
    out, ctype = shrink_crest(src, "image/png")
    assert ctype == "image/webp"
    assert len(out) < len(src)
    with Image.open(io.BytesIO(out)) as img:
        assert max(img.size) <= 128


def test_shrink_crest_keeps_small_or_vector_images():
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
    assert shrink_crest(svg, "image/svg+xml") == (svg, "image/svg+xml")
    assert shrink_crest(b"not an image", "image/png") == (b"not an image", "image/png")


@pytest.mark.parametrize("size", [64, 96])
def test_shrink_crest_never_upscales(size):
    out, _ = shrink_crest(_png(size), "image/png")
    with Image.open(io.BytesIO(out)) as img:
        assert max(img.size) == size
