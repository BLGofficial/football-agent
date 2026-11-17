import asyncio
import hashlib
import json
import os
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Any, List, Tuple
from urllib.parse import urlparse
from aiohttp import web
import httpx

from data_gatherer import fetch_upcoming_fixtures, TEAM_BG_MAP, resolve_team_crest
from api_football import (
    apifootball_client,
    fetch_live_matches,
    fetch_fixture_deep_bundle,
)
from quant_engine import (
    shin_fair_probabilities,
    dixon_coles_projection,
    evaluate_ev_and_kelly,
    synthetic_dutching_analysis,
)
from groq_agent import (
    load_skill_markdown,
    get_config,
    save_config,
    test_groq_connection,
    run_skill_workflow_stream,
    run_agent_chat_stream,
    groq_client,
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


def load_history() -> List[Dict[str, Any]]:
    if HISTORY_PATH.exists():
        try:
            return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def save_history_item(item: Dict[str, Any]):
    items = load_history()
    items.insert(0, item)
    items = items[:30]
    HISTORY_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    persist_history_async(HISTORY_PATH)


def delete_history_item(item_id: str) -> bool:
    items = load_history()
    filtered = [x for x in items if x.get("id") != item_id]
    HISTORY_PATH.write_text(json.dumps(filtered, ensure_ascii=False, indent=2), encoding="utf-8")
    persist_history_async(HISTORY_PATH)
    return len(filtered) < len(items)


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
            resp = web.json_response(
                {"ok": False, "error": f"Вътрешна сървърна грешка: {str(exc)}"},
                status=500,
            )

    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"

    # Enable HTTP compression for non-streaming text/JSON responses to optimize mobile & desktop speed
    ctype = resp.headers.get("Content-Type", "")
    if (
        isinstance(resp, web.Response)
        and "text/event-stream" not in ctype
        and not resp.compression
        and any(t in ctype for t in ("json", "text/", "javascript", "svg", "manifest"))
    ):
        resp.enable_compression()

    return resp


async def handle_index(request: web.Request) -> web.FileResponse:
    resp = web.FileResponse(STATIC_DIR / "index.html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


async def handle_manifest(request: web.Request) -> web.FileResponse:
    resp = web.FileResponse(STATIC_DIR / "manifest.webmanifest")
    resp.headers["Content-Type"] = "application/manifest+json; charset=utf-8"
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


async def handle_service_worker(request: web.Request) -> web.FileResponse:
    resp = web.FileResponse(STATIC_DIR / "sw.js")
    resp.headers["Content-Type"] = "application/javascript; charset=utf-8"
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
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
    return web.json_response({"ok": True, **boot_identity()})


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
        return web.Response(
            body=img_bytes,
            content_type=ctype,
            headers={"Cache-Control": "public, max-age=604800, immutable"},
        )

    digest = hashlib.sha1(raw_url.encode("utf-8")).hexdigest()
    disk_file = LOGOS_CACHE_DIR / f"{digest}.png"
    if disk_file.exists():
        img_bytes = disk_file.read_bytes()
        _logo_mem_cache[raw_url] = (img_bytes, "image/png")
        return web.Response(
            body=img_bytes,
            content_type="image/png",
            headers={"Cache-Control": "public, max-age=604800, immutable"},
        )

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=8.0) as client:
            r = await client.get(raw_url)
            if r.status_code == 200 and r.content:
                ctype = (r.headers.get("content-type") or "image/png").split(";")[0].strip()
                if len(_logo_mem_cache) < 400:
                    _logo_mem_cache[raw_url] = (r.content, ctype)
                try:
                    disk_file.write_bytes(r.content)
                except Exception:
                    pass
                return web.Response(
                    body=r.content,
                    content_type=ctype,
                    headers={"Cache-Control": "public, max-age=604800, immutable"},
                )
    except Exception:
        pass
    return web.Response(status=404)


async def handle_health(request: web.Request) -> web.Response:
    cfg = get_config()
    g_key = cfg.get("groq_api_key", "")
    g_masked = f"{g_key[:8]}...{g_key[-4:]}" if len(g_key) > 12 else "****"
    af_key = cfg.get("apifootball_key", "")
    af_masked = f"{af_key[:8]}...{af_key[-4:]}" if len(af_key) > 12 else "****"
    return web.json_response({
        "ok": True,
        "service": "Квантов Футболен Агент +EV (SKILL.MD)",
        "model": cfg.get("model", "openai/gpt-oss-120b"),
        "masked_key": g_masked,
        "apifootball_masked_key": af_masked,
        "apifootball_quota": apifootball_client.quota_info,
        "default_bankroll": cfg.get("default_bankroll", 1000.0),
        "currency": "€",
        "skill_loaded": bool(load_skill_markdown()),
        "telemetry": groq_client.last_telemetry,
    })


async def handle_config_update(request: web.Request) -> web.Response:
    body = await request.json()
    action = body.get("action")
    if action == "test":
        res = await test_groq_connection()
        return web.json_response(res)
    if action == "test_apifootball":
        af_res = await apifootball_client.check_status()
        return web.json_response(af_res)

    body["currency"] = "€"
    cfg = save_config(body)
    res = await test_groq_connection()
    af_res = await apifootball_client.check_status()
    return web.json_response({
        **res,
        "apifootball": af_res,
        "default_bankroll": cfg.get("default_bankroll", 1000.0),
        "currency": "€",
    })


async def handle_live_matches(request: web.Request) -> web.Response:
    force = request.query.get("refresh") == "1"
    data = await fetch_live_matches(TEAM_BG_MAP, force_refresh=force)
    return web.json_response(data)


async def handle_live_fixture_detail(request: web.Request) -> web.Response:
    fid = int(request.match_info.get("fixture_id", "0"))
    force = request.query.get("refresh") == "1"
    bundle = await fetch_fixture_deep_bundle(fid, TEAM_BG_MAP, force_refresh=force)
    return web.json_response({"ok": bundle.get("found", False), **bundle})


async def handle_skill(request: web.Request) -> web.Response:
    md = load_skill_markdown()
    return web.json_response({
        "ok": True,
        "skill_name": "football-betting-market-analysis",
        "source_pdf": "Football Betting Market Analysis Skill.pdf",
        "markdown": md,
    })


async def handle_fixtures(request: web.Request) -> web.Response:
    now = time.time()
    if now - _fixtures_cache["ts"] < 300 and _fixtures_cache["items"]:
        return web.json_response({"ok": True, "fixtures": _fixtures_cache["items"]})
    items = await fetch_upcoming_fixtures(12)
    _fixtures_cache["ts"] = now
    _fixtures_cache["items"] = items
    return web.json_response({"ok": True, "fixtures": items})


async def handle_history_list(request: web.Request) -> web.Response:
    items = load_history()
    summaries = []
    for x in items:
        mm = x.get("match_meta") or {}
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
    return web.json_response({"ok": True, "items": summaries})


async def handle_history_delete(request: web.Request) -> web.Response:
    item_id = request.match_info.get("id", "")
    deleted = delete_history_item(item_id)
    return web.json_response({"ok": True, "deleted": deleted})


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

    return web.json_response({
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
        return web.json_response({"ok": False, "error": "Моля, въведете мач за анализ."}, status=400)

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
    app.router.add_delete("/api/history/{id}", handle_history_delete)
    app.router.add_post("/api/calculate", handle_calculate)
    app.router.add_post("/api/analyze", handle_analyze_sse)
    app.router.add_post("/api/chat", handle_chat_sse)
    app.router.add_static("/static", STATIC_DIR, show_index=False)
    app.on_startup.append(_start_background_tasks)
    return app


if __name__ == "__main__":
    app = create_app()
    port = int(os.environ.get("PORT", "8000"))
    web.run_app(app, host="0.0.0.0", port=port, print=lambda msg: print(msg, flush=True))
