import asyncio
import functools
import hashlib
import hmac
import json
import os
import logging
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from urllib.parse import urlparse
from aiohttp import web
import httpx

from data_gatherer import fetch_upcoming_fixtures, TEAM_BG_MAP, resolve_team_crest
from api_football import (
    apifootball_client,
    fetch_live_matches,
    fetch_fixture_deep_bundle,
    get_apifootball_key,
)
from image_utils import shrink_crest
from seo import SITE_NAME, normalize_view, public_origin, render_head_tokens, robots_txt, sitemap_xml
from static_assets import REVALIDATE, asset_response, build_asset, cache_policy, load_asset, resolve_static, versioned_url
from quant_engine import (
    shin_fair_probabilities,
    dixon_coles_projection,
    evaluate_ev_and_kelly,
    synthetic_dutching_analysis,
)
from key_mask import mask_key
from groq_agent import (
    load_skill_markdown,
    get_config,
    save_config,
    test_groq_connection,
    run_skill_workflow_stream,
    run_agent_chat_stream,
    groq_client,
    groq_api_key,
    GroqNotConfiguredError,
)
from state_sync import (
    boot_identity,
    persist_history_async,
    restore_history_async,
)

BASE_DIR = Path(__file__).resolve().parent
# Container logs are the only view of boot, cold starts and history mirroring.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# A presigned storage URL is a bearer credential for its validity window, so the
# HTTP client's INFO lines stay out of the shared deployment log.
logging.getLogger("httpx").setLevel(logging.WARNING)

STATIC_DIR = BASE_DIR / "static"
ICONS_DIR = STATIC_DIR / "icons"
DATA_DIR = Path(os.environ.get("FOOTBALL_DATA_DIR") or (BASE_DIR / "data"))
LOGOS_CACHE_DIR = DATA_DIR / "logos_cache"
HISTORY_PATH = DATA_DIR / "history.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOGOS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
ICONS_DIR.mkdir(parents=True, exist_ok=True)

_fixtures_cache: Dict[str, Any] = {"ts": 0.0, "items": []}
_logo_mem_cache: Dict[str, Tuple[bytes, str]] = {}
ALLOWED_LOGO_HOSTS = {
    "media.api-sports.io",
    "a.espncdn.com",
    "crests.football-data.org",
    "upload.wikimedia.org",
}
# Bumped when the crest transform changes so stale disk entries are not reused.
LOGO_CACHE_VERSION = "w128-webp"
CREST_EXT_BY_TYPE = {
    "image/webp": ".webp",
    "image/png": ".png",
    "image/svg+xml": ".svg",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
}
CREST_HEADERS = {
    "Cache-Control": "public, max-age=604800, immutable",
    # Proxied SVGs come from user-upload hosts; never let one run as a document here.
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    "X-Content-Type-Options": "nosniff",
}
# Only CSS/JS get ?v= hashes: fonts are preloaded by the exact URL the CSS requests.
ASSET_REF_RE = re.compile(r'((?:src|href)=")/static/([^"?#]+\.(?:css|js))"')
_index_cache: Dict[Tuple[str, str, str], Any] = {}
# Fields the history list needs; reports and quant tables load on demand.
HISTORY_SUMMARY_META = ("home_team_bg", "away_team_bg", "competition_bg", "home_logo", "away_logo")

# Cyrillic stays UTF-8 (2 bytes/char) instead of \uXXXX escapes (6 bytes/char).
json_response = functools.partial(web.json_response, dumps=functools.partial(json.dumps, ensure_ascii=False))


# Parsed history.json, reused while the file is unchanged. Each item carries its full report
# (~46 KB), so at the 30-item cap a parse per list/detail request blocked the event loop for
# ~15 ms. Keyed by path, mtime and size so a rewrite outside this module (state_sync's restore,
# an edit by hand) is picked up on the next read.
_history_cache: Dict[str, Any] = {"key": None, "items": []}


def _history_key() -> Optional[Tuple[str, int, int]]:
    try:
        st = HISTORY_PATH.stat()
    except OSError:
        return None
    return (str(HISTORY_PATH), st.st_mtime_ns, st.st_size)


def load_history() -> List[Dict[str, Any]]:
    """Saved analyses, newest first. The list and its items are the cache's own: copy before changing them."""
    key = _history_key()
    if key is None:
        return []
    if key != _history_cache["key"]:
        try:
            items = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        except Exception:
            return []
        _history_cache.update(key=key, items=items)
    return _history_cache["items"]


def _write_history(items: List[Dict[str, Any]]) -> None:
    HISTORY_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    _history_cache.update(key=_history_key(), items=items)
    persist_history_async(HISTORY_PATH)


def save_history_item(item: Dict[str, Any]):
    _write_history([item] + load_history()[:29])


def delete_history_item(item_id: str) -> bool:
    items = load_history()
    filtered = [x for x in items if x.get("id") != item_id]
    if len(filtered) == len(items):
        # Nothing matched: a rewrite would change no data but still re-upload the file to the mirror.
        return False
    _write_history(filtered)
    return True


@web.middleware
async def cors_perf_and_iframe_middleware(request: web.Request, handler):
    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        try:
            resp = await handler(request)
        except web.HTTPException as ex:
            resp = ex
        except Exception as exc:
            resp = json_response(
                {"ok": False, "error": f"Вътрешна сървърна грешка: {str(exc)}"},
                status=500,
            )

    # No CORS headers: the PWA only calls its own origin, and a wildcard let any website
    # read the API and drive its write endpoints from a visitor's browser.

    # Enable HTTP compression for non-streaming text/JSON responses to optimize mobile & desktop speed
    ctype = resp.headers.get("Content-Type", "")
    if (
        isinstance(resp, web.Response)
        and "text/event-stream" not in ctype
        and not resp.compression
        # Precompressed static assets already carry Content-Encoding.
        and "Content-Encoding" not in resp.headers
        and resp.status != 304
        and any(t in ctype for t in ("json", "text/", "javascript", "svg", "manifest", "xml"))
    ):
        resp.enable_compression()

    return resp


def _rendered_index(origin: str, view: str):
    """index.html with hashed asset URLs and the view's SEO head, gzipped once."""
    template_asset = load_asset(STATIC_DIR / "index.html")
    template = template_asset.body.decode("utf-8")
    refs = sorted({m.group(2) for m in ASSET_REF_RE.finditer(template)})
    versions = {rel: load_asset(STATIC_DIR / rel).version for rel in refs}
    # The share image is named by content hash too: link previews cache it by URL.
    og_image = versioned_url(STATIC_DIR, "og-image.png")
    key = (origin, view, template_asset.version + "".join(versions[r] for r in refs) + og_image)
    cached = _index_cache.get(key)
    if cached is not None:
        return cached
    doc = ASSET_REF_RE.sub(lambda m: f'{m.group(1)}/static/{m.group(2)}?v={versions[m.group(2)]}"', template)
    asset = build_asset(render_head_tokens(doc, origin, view, og_image).encode("utf-8"), ".html")
    # Bounded: without PUBLIC_URL the origin comes from request headers.
    if len(_index_cache) > 64:
        _index_cache.clear()
    _index_cache[key] = asset
    return asset


async def handle_index(request: web.Request) -> web.Response:
    view = normalize_view(request.query.get("view", "dashboard"))
    return asset_response(request, _rendered_index(public_origin(request), view), REVALIDATE)


async def handle_static(request: web.Request) -> web.Response:
    rel = request.match_info["path"]
    path = resolve_static(STATIC_DIR, rel)
    if path is None:
        raise web.HTTPNotFound()
    asset = load_asset(path)
    return asset_response(request, asset, cache_policy(rel, request.query.get("v"), asset))


async def handle_robots(request: web.Request) -> web.Response:
    return web.Response(text=robots_txt(public_origin(request)), content_type="text/plain", charset="utf-8")


async def handle_sitemap(request: web.Request) -> web.Response:
    mtime = (STATIC_DIR / "index.html").stat().st_mtime
    return web.Response(text=sitemap_xml(public_origin(request), mtime), content_type="application/xml", charset="utf-8")


async def handle_manifest(request: web.Request) -> web.Response:
    return asset_response(request, load_asset(STATIC_DIR / "manifest.webmanifest"), "public, max-age=3600")


async def handle_service_worker(request: web.Request) -> web.Response:
    # no-cache, not no-store: browsers already byte-compare SW updates, and
    # no-store would also evict the page from the back/forward cache.
    resp = asset_response(request, load_asset(STATIC_DIR / "sw.js"), REVALIDATE)
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


async def handle_apple_touch_icon(request: web.Request) -> web.FileResponse:
    resp = web.FileResponse(ICONS_DIR / "apple-touch-icon.png")
    resp.headers["Cache-Control"] = "public, max-age=604800"
    return resp


async def handle_favicon(request: web.Request) -> web.FileResponse:
    svg_path = ICONS_DIR / "favicon.svg"
    png_path = ICONS_DIR / "favicon-32.png"
    if request.path.endswith(".svg") and svg_path.exists():
        resp = web.FileResponse(svg_path)
        resp.headers["Content-Type"] = "image/svg+xml"
    else:
        resp = web.FileResponse(png_path)
        resp.headers["Content-Type"] = "image/png"
    resp.headers["Cache-Control"] = "public, max-age=604800"
    return resp


async def handle_healthz(request: web.Request) -> web.Response:
    """Unauthenticated readiness probe carrying process identity."""
    return json_response({"ok": True, **boot_identity()})


async def handle_routes_manifest(request: web.Request) -> web.FileResponse:
    """Page route manifest consumed by the hosting platform."""
    resp = web.FileResponse(STATIC_DIR / "manus-routes.json")
    resp.headers["Content-Type"] = "application/json; charset=utf-8"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


async def handle_logo_proxy(request: web.Request) -> web.Response:
    """Fast cached team crest proxy for CORS-clean, PWA-cacheable high-DPI logos."""
    raw_url = (request.query.get("url") or "").strip()
    team_q = (request.query.get("team") or "").strip()
    if not raw_url and team_q:
        raw_url = resolve_team_crest(team_q, team_q)

    if not raw_url:
        return web.Response(status=404)

    parsed = urlparse(raw_url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_LOGO_HOSTS:
        return web.Response(status=403)

    if raw_url in _logo_mem_cache:
        img_bytes, ctype = _logo_mem_cache[raw_url]
        return web.Response(body=img_bytes, content_type=ctype, headers=CREST_HEADERS)

    digest = hashlib.sha1(f"{LOGO_CACHE_VERSION}:{raw_url}".encode("utf-8")).hexdigest()
    for ctype, ext in CREST_EXT_BY_TYPE.items():
        disk_file = LOGOS_CACHE_DIR / f"{digest}{ext}"
        if disk_file.exists():
            img_bytes = disk_file.read_bytes()
            _logo_mem_cache[raw_url] = (img_bytes, ctype)
            return web.Response(body=img_bytes, content_type=ctype, headers=CREST_HEADERS)

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=8.0) as client:
            r = await client.get(raw_url)
            if r.status_code == 200 and r.content:
                ctype = (r.headers.get("content-type") or "image/png").split(";")[0].strip()
                # Pillow decoding is CPU-bound; keep it off the event loop.
                img_bytes, ctype = await asyncio.to_thread(shrink_crest, r.content, ctype)
                if len(_logo_mem_cache) < 400:
                    _logo_mem_cache[raw_url] = (img_bytes, ctype)
                try:
                    (LOGOS_CACHE_DIR / f"{digest}{CREST_EXT_BY_TYPE.get(ctype, '.bin')}").write_bytes(img_bytes)
                except Exception:
                    pass
                return web.Response(body=img_bytes, content_type=ctype, headers=CREST_HEADERS)
    except Exception:
        pass
    return web.Response(status=404)


async def handle_health(request: web.Request) -> web.Response:
    cfg = get_config()
    g_key = cfg.get("groq_api_key", "")
    g_masked = mask_key(g_key)
    af_key = cfg.get("apifootball_key", "")
    af_masked = mask_key(af_key)
    return json_response({
        "ok": True,
        "service": SITE_NAME,
        "model": cfg.get("model", "openai/gpt-oss-120b"),
        "masked_key": g_masked,
        "groq_configured": bool(g_key),
        "apifootball_configured": bool(get_apifootball_key()),
        "apifootball_masked_key": af_masked,
        "apifootball_quota": apifootball_client.quota_info,
        "default_bankroll": cfg.get("default_bankroll", 1000.0),
        "currency": "€",
        "skill_loaded": bool(load_skill_markdown()),
        "telemetry": groq_client.last_telemetry,
        # Lets the Settings screen go read-only up front instead of failing on save. A refused
        # save already tells anyone this much; the token itself never leaves the server.
        "settings_locked": not _admin_token(),
    })


def _admin_token() -> str:
    """ADMIN_TOKEN as configured; one read shared by the gate and the health flag so they agree.

    Read per request so rotating ADMIN_TOKEN only needs a restart, never a code change.
    """
    return os.environ.get("ADMIN_TOKEN", "")


def _admin_denied(request: web.Request):
    """None when the request carries the admin token, else the 401/403 response to send."""
    token = _admin_token()
    if not token:
        # Fail closed: without a configured token nobody may change keys at runtime.
        return json_response(
            {"ok": False, "error": "Промяната на настройките е изключена. Задайте ADMIN_TOKEN на сървъра."},
            status=403,
        )
    scheme, _, given = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(given.strip().encode(), token.encode()):
        return json_response(
            {"ok": False, "error": "Невалиден администраторски токен."},
            status=401,
            headers={"WWW-Authenticate": 'Bearer realm="config"'},
        )
    return None


async def handle_config_update(request: web.Request) -> web.Response:
    # Checked before reading the body: an unauthenticated caller gets nothing parsed.
    denied = _admin_denied(request)
    if denied is not None:
        return denied
    body = await request.json()
    action = body.get("action")
    if action == "test":
        res = await test_groq_connection()
        return json_response(res)
    if action == "test_apifootball":
        af_res = await apifootball_client.check_status()
        return json_response(af_res)

    body["currency"] = "€"
    cfg = save_config(body)
    res = await test_groq_connection()
    af_res = await apifootball_client.check_status()
    return json_response({
        **res,
        # "ok" is the Groq check; "saved" says the settings themselves were stored.
        "saved": True,
        "apifootball": af_res,
        "default_bankroll": cfg.get("default_bankroll", 1000.0),
        "currency": "€",
    })


def _apifootball_missing() -> web.Response:
    # A missing key is configuration state, not a server fault: answer 200 so the
    # client renders an empty state instead of logging a failed request.
    return json_response({
        "ok": False,
        "configured": False,
        "matches": [],
        "error": "API-Football ключът не е конфигуриран.",
    })


async def handle_live_matches(request: web.Request) -> web.Response:
    if not get_apifootball_key():
        return _apifootball_missing()
    force = request.query.get("refresh") == "1"
    try:
        data = await fetch_live_matches(TEAM_BG_MAP, force_refresh=force)
    except Exception as exc:
        # Provider bodies can echo request details; log them, do not return them.
        logging.getLogger("server").warning("live matches fetch failed: %s", exc)
        return json_response(
            {"ok": False, "configured": True, "matches": [], "error": "API-Football е временно недостъпен."},
            status=502,
        )
    return json_response({"configured": True, **data})


async def handle_live_fixture_detail(request: web.Request) -> web.Response:
    if not get_apifootball_key():
        return _apifootball_missing()
    fid = int(request.match_info.get("fixture_id", "0"))
    force = request.query.get("refresh") == "1"
    bundle = await fetch_fixture_deep_bundle(fid, TEAM_BG_MAP, force_refresh=force)
    return json_response({"ok": bundle.get("found", False), **bundle})


async def handle_skill(request: web.Request) -> web.Response:
    md = load_skill_markdown()
    return json_response({
        "ok": True,
        "skill_name": "football-betting-market-analysis",
        "source_pdf": "Football Betting Market Analysis Skill.pdf",
        "markdown": md,
    })


async def handle_fixtures(request: web.Request) -> web.Response:
    now = time.time()
    if now - _fixtures_cache["ts"] < 300 and _fixtures_cache["items"]:
        return json_response({"ok": True, "fixtures": _fixtures_cache["items"]})
    items = await fetch_upcoming_fixtures(12)
    _fixtures_cache["ts"] = now
    _fixtures_cache["items"] = items
    return json_response({"ok": True, "fixtures": items})


def _history_summary(x: Dict[str, Any]) -> Dict[str, Any]:
    mm = x.get("match_meta") or {}
    meta = {k: mm.get(k) for k in HISTORY_SUMMARY_META if mm.get(k)}
    meta["home_logo"] = x.get("home_logo") or mm.get("home_logo") or resolve_team_crest("", mm.get("home_team_bg", ""))
    meta["away_logo"] = x.get("away_logo") or mm.get("away_logo") or resolve_team_crest("", mm.get("away_team_bg", ""))
    return {
        "id": x.get("id"),
        "created_at": x.get("created_at"),
        "match_title": x.get("match_title"),
        "competition": x.get("competition"),
        "best_bet": x.get("best_bet"),
        "best_ev": x.get("best_ev"),
        "home_logo": meta["home_logo"],
        "away_logo": meta["away_logo"],
        "match_meta": meta,
    }


async def handle_history_detail(request: web.Request) -> web.Response:
    item_id = request.match_info.get("id", "")
    item = next((x for x in load_history() if x.get("id") == item_id), None)
    if item is None:
        return json_response({"ok": False, "error": "Анализът не е намерен."}, status=404)
    return json_response({"ok": True, "item": item})


async def handle_history_list(request: web.Request) -> web.Response:
    items = load_history()
    if request.query.get("summary") == "1":
        return json_response({"ok": True, "items": [_history_summary(x) for x in items]})
    summaries = []
    for x in items:
        # A copy: the logos added below belong to this response, not to the cached item.
        mm = dict(x.get("match_meta") or {})
        h_bg = mm.get("home_team_bg", "")
        a_bg = mm.get("away_team_bg", "")
        h_logo = x.get("home_logo") or mm.get("home_logo") or resolve_team_crest("", h_bg)
        a_logo = x.get("away_logo") or mm.get("away_logo") or resolve_team_crest("", a_bg)
        mm["home_logo"] = h_logo
        mm["away_logo"] = a_logo
        summaries.append({
            "id": x.get("id"),
            "created_at": x.get("created_at"),
            "match_title": x.get("match_title"),
            "competition": x.get("competition"),
            "best_bet": x.get("best_bet"),
            "best_ev": x.get("best_ev"),
            "home_logo": h_logo,
            "away_logo": a_logo,
            "match_meta": mm,
            "quant": x.get("quant"),
            "report_markdown": x.get("report_markdown"),
        })
    return json_response({"ok": True, "items": summaries})


async def handle_history_delete(request: web.Request) -> web.Response:
    item_id = request.match_info.get("id", "")
    deleted = delete_history_item(item_id)
    return json_response({"ok": True, "deleted": deleted})


async def handle_calculate(request: web.Request) -> web.Response:
    body = await request.json()
    k1 = float(body.get("k1", 2.05))
    kx = float(body.get("kx", 3.45))
    k2 = float(body.get("k2", 3.60))
    lh = float(body.get("lambda_home", 1.55))
    la = float(body.get("lambda_away", 1.15))
    rho = float(body.get("rho", -0.09))
    target_prob = float(body.get("p_model_pct", 52.0)) / 100.0
    target_odds = float(body.get("k_available", 2.05))
    bankroll = float(body.get("bankroll", 1000.0))
    retail_1x = float(body.get("retail_dc_1x", 1.26))
    retail_x2 = float(body.get("retail_dc_x2", 1.72))

    shin_res = shin_fair_probabilities([k1, kx, k2])
    dc_res = dixon_coles_projection(lh, la, rho=rho)
    ev_res = evaluate_ev_and_kelly(target_prob, target_odds)
    ev_res["stake_currency"] = round(bankroll * (ev_res["quarter_kelly_pct"] / 100.0), 2)

    dutch_res = synthetic_dutching_analysis(
        best_1x2=(k1, kx, k2),
        best_books_1x2=("Избран пазар", "Избран пазар", "Избран пазар"),
        retail_dc_1x=retail_1x,
        retail_dc_x2=retail_x2,
        retail_dc_12=1.28,
        retail_dnb_1=round(max(1.08, k1 * (1.0 - 1.0 / kx) - 0.05), 2),
        retail_dnb_2=round(max(1.08, k2 * (1.0 - 1.0 / kx) - 0.06), 2),
    )

    return json_response({
        "ok": True,
        "currency": "€",
        "shin": shin_res,
        "dixon_coles": dc_res,
        "ev_kelly": ev_res,
        "dutching": dutch_res,
    })


async def handle_analyze_sse(request: web.Request) -> web.StreamResponse:
    body = await request.json()
    match_query = (body.get("match") or "").strip()
    if not match_query:
        return json_response({"ok": False, "error": "Моля, въведете мач за анализ."}, status=400)

    cfg = get_config()
    bankroll = float(body.get("bankroll") or cfg.get("default_bankroll", 1000.0))
    currency = "€"
    custom_odds = body.get("custom_odds") or {}
    fixture_id = body.get("fixture_id")

    resp = web.StreamResponse(
        status=200,
        reason="OK",
        headers={
            "Content-Type": "text/event-stream; charset=utf-8",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
    await resp.prepare(request)

    async def send_event(obj: Dict[str, Any]):
        data_line = f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"
        await resp.write(data_line.encode("utf-8"))

    # Without a key the first Groq call fails; skip the "Step 1" phase and end with one clear error.
    if not groq_api_key(cfg):
        await send_event({"type": "error", "message": str(GroqNotConfiguredError())})
        await resp.write_eof()
        return resp

    try:
        async for ev in run_skill_workflow_stream(
            match_input=match_query,
            bankroll=bankroll,
            currency=currency,
            custom_odds=custom_odds,
            fixture_id=int(fixture_id) if fixture_id else None,
        ):
            if ev.get("type") == "complete":
                mm = ev.get("match_meta", {})
                qr = ev.get("quant", {})
                best_h = qr.get("highlights", {}).get("best_overall", {})
                now_bg = datetime.now(timezone(timedelta(hours=2))).strftime("%d.%m.%Y %H:%M")
                record = {
                    "id": str(uuid.uuid4())[:8],
                    "created_at": now_bg,
                    "match_title": f"{mm.get('home_team_bg', '')} – {mm.get('away_team_bg', '')}",
                    "competition": mm.get("competition_bg", ""),
                    "best_bet": best_h.get("selection", ""),
                    "best_ev": best_h.get("ev_pct", 0.0),
                    "home_logo": mm.get("home_logo", ""),
                    "away_logo": mm.get("away_logo", ""),
                    "match_meta": mm,
                    "quant": qr,
                    "report_markdown": ev.get("report_markdown", ""),
                }
                save_history_item(record)
                ev["history_id"] = record["id"]
            await send_event(ev)
    except Exception as exc:
        await send_event({
            "type": "error",
            "message": f"Грешка при изпълнение на работния процес: {str(exc)}",
        })

    await resp.write_eof()
    return resp


async def handle_chat_sse(request: web.Request) -> web.StreamResponse:
    body = await request.json()
    messages = body.get("messages") or []
    active_analysis = body.get("active_analysis")
    language = body.get("language") if body.get("language") in {"bg", "en"} else "bg"

    resp = web.StreamResponse(
        status=200,
        reason="OK",
        headers={
            "Content-Type": "text/event-stream; charset=utf-8",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
    await resp.prepare(request)

    async def send_event(obj: Dict[str, Any]):
        data_line = f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"
        await resp.write(data_line.encode("utf-8"))

    if not groq_api_key():
        await send_event({"type": "error", "message": str(GroqNotConfiguredError())})
        await resp.write_eof()
        return resp

    try:
        async for ev in run_agent_chat_stream(messages, active_analysis=active_analysis, language=language):
            await send_event(ev)
    except Exception as exc:
        await send_event({
            "type": "error",
            "message": f"Грешка при комуникация с Groq агента: {str(exc)}",
        })

    await resp.write_eof()
    return resp


async def _start_background_tasks(app: web.Application) -> None:
    """Restore the durable history copy without delaying the health probe."""
    restore_history_async(HISTORY_PATH)
    cfg = get_config()
    if not cfg.get("groq_api_key"):
        print("WARNING: GROQ_API_KEY is not set - analysis and chat stay unavailable.", flush=True)
    if not cfg.get("apifootball_key"):
        print("WARNING: APIFOOTBALL_KEY is not set - live match data stays unavailable.", flush=True)


def create_app() -> web.Application:
    app = web.Application(middlewares=[cors_perf_and_iframe_middleware], client_max_size=10 * 1024 * 1024)
    app.router.add_get("/", handle_index)
    app.router.add_get("/robots.txt", handle_robots)
    app.router.add_get("/sitemap.xml", handle_sitemap)
    app.router.add_get("/manifest.webmanifest", handle_manifest)
    app.router.add_get("/sw.js", handle_service_worker)
    app.router.add_get("/apple-touch-icon.png", handle_apple_touch_icon)
    app.router.add_get("/favicon.ico", handle_favicon)
    app.router.add_get("/favicon.svg", handle_favicon)
    app.router.add_get("/api/logo-proxy", handle_logo_proxy)
    app.router.add_get("/api/health", handle_health)
    app.router.add_get("/healthz", handle_healthz)
    app.router.add_get("/manus-routes.json", handle_routes_manifest)
    app.router.add_post("/api/config", handle_config_update)
    app.router.add_get("/api/live", handle_live_matches)
    app.router.add_get("/api/live/{fixture_id}", handle_live_fixture_detail)
    app.router.add_get("/api/skill", handle_skill)
    app.router.add_get("/api/fixtures", handle_fixtures)
    app.router.add_get("/api/history", handle_history_list)
    app.router.add_get("/api/history/{id}", handle_history_detail)
    app.router.add_delete("/api/history/{id}", handle_history_delete)
    app.router.add_post("/api/calculate", handle_calculate)
    app.router.add_post("/api/analyze", handle_analyze_sse)
    app.router.add_post("/api/chat", handle_chat_sse)
    app.router.add_get("/static/{path:.+}", handle_static)
    app.on_startup.append(_start_background_tasks)
    return app


if __name__ == "__main__":
    app = create_app()
    port = int(os.environ.get("PORT", "8000"))
    web.run_app(app, host="0.0.0.0", port=port, print=lambda msg: print(msg, flush=True))
