import asyncio
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional
import httpx

from key_mask import mask_key

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("FOOTBALL_DATA_DIR") or (BASE_DIR / "data"))
CACHE_PATH = DATA_DIR / "apifootball_cache.json"
CONFIG_PATH = DATA_DIR / "config.json"

DEFAULT_APIFOOTBALL_KEY = os.environ.get("APIFOOTBALL_KEY", "")
APIFOOTBALL_BASE = "https://v3.football.api-sports.io"
SOFIA_TZ = timezone(timedelta(hours=2))

STATUS_BG_MAP = {
    "1H": "1-во полувреме",
    "HT": "Почивка",
    "2H": "2-ро полувреме",
    "ET": "Продължения",
    "BT": "Пауза прод.",
    "P": "Дузпи",
    "LIVE": "На живо",
    "INT": "Прекъснат",
    "NS": "Предстоящ",
    "FT": "Краен резултат",
    "AET": "След прод.",
    "PEN": "След дузпи",
    "PST": "Отложен",
    "CANC": "Отменен",
    "ABD": "Прекратен",
}

COUNTRY_BG_MAP = {
    "World": "Свят / УЕФА",
    "Europe": "Европа",
    "England": "Англия",
    "Spain": "Испания",
    "Italy": "Италия",
    "Germany": "Германия",
    "France": "Франция",
    "Bulgaria": "България",
    "Netherlands": "Нидерландия",
    "Portugal": "Португалия",
    "Turkey": "Турция",
    "Brazil": "Бразилия",
    "Argentina": "Аржентина",
    "Greece": "Гърция",
    "Serbia": "Сърбия",
    "Romania": "Румъния",
    "Scotland": "Шотландия",
    "Belgium": "Белгия",
    "Switzerland": "Швейцария",
    "Austria": "Австрия",
    "Poland": "Полша",
    "Denmark": "Дания",
    "Norway": "Норвегия",
    "Sweden": "Швеция",
    "Colombia": "Колумбия",
    "Mexico": "Мексико",
    "USA": "САЩ",
}

LEAGUE_NAME_BG_MAP = {
    "UEFA Nations League": "УЕФА Лига на нациите",
    "UEFA Champions League": "Шампионска лига",
    "UEFA Europa League": "Лига Европа",
    "UEFA Europa Conference League": "Лига на конференциите",
    "Premier League": "Висша лига",
    "La Liga": "Ла Лига",
    "Serie A": "Серия А",
    "Bundesliga": "Бундеслига",
    "Ligue 1": "Лига 1",
    "First League": "Първа професионална лига",
    "Parva Liga": "Първа лига (България)",
    "Friendlies": "Международни контроли",
    "World Cup - Qualification Europe": "Световни квалификации (УЕФА)",
    "World Cup - Qualification South America": "Световни квалификации (КОНМЕБОЛ)",
    "Euro Championship - Qualification": "Европейски квалификации",
}

STAT_TYPE_BG_MAP = {
    "Shots on Goal": "Точни удари",
    "Shots off Goal": "Удари извън вратата",
    "Total Shots": "Общо удари",
    "Blocked Shots": "Блокирани удари",
    "Shots insidebox": "Удари от нак. поле",
    "Shots outsidebox": "Удари извън нак. поле",
    "Fouls": "Нарушения",
    "Corner Kicks": "Корнери",
    "Offsides": "Засади",
    "Ball Possession": "Притежание на топката",
    "Yellow Cards": "Жълти картони",
    "Red Cards": "Червени картони",
    "Goalkeeper Saves": "Спасявания на вратаря",
    "Total passes": "Общо подавания",
    "Passes accurate": "Точни подавания",
    "Passes %": "Точност на пасовете",
    "expected_goals": "Очаквани голове (xG)",
    "goals_prevented": "Предотвратени голове",
}


def get_apifootball_key() -> str:
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if cfg.get("apifootball_key"):
                return str(cfg["apifootball_key"]).strip()
        except Exception:
            pass
    return DEFAULT_APIFOOTBALL_KEY


class ApiFootballClient:
    def __init__(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._cache: Dict[str, Dict[str, Any]] = self._load_disk_cache()
        self.quota_info: Dict[str, Any] = {
            "limit_day": 100,
            "remaining_day": None,
            "plan": "Free",
            "active": True,
        }

    def _load_disk_cache(self) -> Dict[str, Dict[str, Any]]:
        if CACHE_PATH.exists():
            try:
                return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_disk_cache(self):
        try:
            # Prune expired entries older than 6 hours to keep cache file tiny
            now = time.time()
            pruned = {
                k: v for k, v in self._cache.items()
                if now - v.get("ts", 0) < 21600
            }
            self._cache = pruned
            CACHE_PATH.write_text(json.dumps(pruned, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _update_quota_headers(self, headers: httpx.Headers):
        lim = headers.get("x-ratelimit-requests-limit")
        rem = headers.get("x-ratelimit-requests-remaining")
        if lim and lim.isdigit():
            self.quota_info["limit_day"] = int(lim)
        if rem and rem.isdigit():
            self.quota_info["remaining_day"] = int(rem)

    async def get_cached(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        ttl_sec: int = 120,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        key_str = f"{endpoint}?{json.dumps(params or {}, sort_keys=True)}"
        now = time.time()

        if not force_refresh and key_str in self._cache:
            entry = self._cache[key_str]
            if now - entry.get("ts", 0) < ttl_sec:
                return entry.get("data", {})

        api_key = get_apifootball_key()
        headers = {"x-apisports-key": api_key}
        async with httpx.AsyncClient(timeout=14.0) as client:
            resp = await client.get(f"{APIFOOTBALL_BASE}{endpoint}", params=params, headers=headers)
            self._update_quota_headers(resp.headers)
            if resp.status_code != 200:
                raise RuntimeError(f"API-Football HTTP {resp.status_code}: {resp.text[:200]}")
            data = resp.json()

        # Only cache if no rate-limit/auth errors
        errs = data.get("errors")
        if not errs or (isinstance(errs, list) and len(errs) == 0):
            self._cache[key_str] = {"ts": now, "data": data}
            self._save_disk_cache()
        return data

    async def check_status(self) -> Dict[str, Any]:
        """Note: /status does NOT consume daily quota on API-Football v3!"""
        api_key = get_apifootball_key()
        masked = mask_key(api_key)
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(f"{APIFOOTBALL_BASE}/status", headers={"x-apisports-key": api_key})
            if resp.status_code != 200:
                return {"ok": False, "error": f"HTTP {resp.status_code}"}
            data = resp.json()
            errs = data.get("errors")
            if errs:
                return {"ok": False, "error": str(errs)}
            r_obj = data.get("response") or {}
            reqs = r_obj.get("requests") or {}
            sub = r_obj.get("subscription") or {}
            limit_day = int(reqs.get("limit_day", 100))
            current_day = int(reqs.get("current", 0))
            remaining = max(0, limit_day - current_day)
            self.quota_info = {
                "limit_day": limit_day,
                "current_day": current_day,
                "remaining_day": remaining,
                "plan": sub.get("plan", "Free"),
                "end": (sub.get("end") or "")[:10],
                "active": bool(sub.get("active", True)),
            }
            return {
                "ok": True,
                "masked_key": masked,
                "quota": self.quota_info,
            }


apifootball_client = ApiFootballClient()


def _translate_team(name: str, fallback_map: Dict[str, str]) -> str:
    if not name:
        return ""
    if name in fallback_map:
        return fallback_map[name]
    # Additional common API-Football aliases
    extra = {
        "FYR Macedonia": "Северна Македония",
        "Bosnia & Herzegovina": "Босна и Херцеговина",
        "Rep. Of Ireland": "Република Ирландия",
        "Czech Republic": "Чехия",
        "Turkiye": "Турция",
        "Turkey": "Турция",
        "Faroe Islands": "Фарьорски острови",
        "Kazakhstan": "Казахстан",
        "Slovakia": "Словакия",
        "Moldova": "Молдова",
        "Iceland": "Исландия",
        "Luxembourg": "Люксембург",
        "Andorra": "Андора",
        "Azerbaijan": "Азербайджан",
        "Albania": "Албания",
        "Croatia": "Хърватия",
        "Spain": "Испания",
        "France": "Франция",
        "Italy": "Италия",
        "England": "Англия",
        "Belgium": "Белгия",
        "Brazil": "Бразилия",
        "Argentina": "Аржентина",
        "Ludogorets": "Лудогорец",
        "Levski Sofia": "Левски София",
        "CSKA Sofia": "ЦСКА София",
        "Botev Plovdiv": "Ботев Пловдив",
        "Cherno More Varna": "Черно море Варна",
        "Lokomotiv Plovdiv": "Локомотив Пловдив",
        "Spartak Varna": "Спартак Варна",
        "Arda Kardzhali": "Арда Кърджали",
        "Slavia Sofia": "Славия София",
        "Beroe": "Берое",
    }
    return extra.get(name, name)


def format_fixture_card(item: Dict[str, Any], team_bg_map: Dict[str, str]) -> Dict[str, Any]:
    fx = item.get("fixture") or {}
    lg = item.get("league") or {}
    tm = item.get("teams") or {}
    gl = item.get("goals") or {}
    sc = item.get("score") or {}
    evs = item.get("events") or []

    st = fx.get("status") or {}
    short_st = st.get("short", "NS")
    elapsed = st.get("elapsed")
    extra_min = st.get("extra")

    home_en = (tm.get("home") or {}).get("name", "")
    away_en = (tm.get("away") or {}).get("name", "")
    home_bg = _translate_team(home_en, team_bg_map)
    away_bg = _translate_team(away_en, team_bg_map)

    country_en = lg.get("country", "")
    country_bg = COUNTRY_BG_MAP.get(country_en, country_en)
    lg_en = lg.get("name", "")
    lg_bg = LEAGUE_NAME_BG_MAP.get(lg_en, lg_en)

    dt_iso = fx.get("date", "")
    try:
        dt_s = datetime.fromisoformat(dt_iso.replace("Z", "+00:00")).astimezone(SOFIA_TZ)
        date_bg = dt_s.strftime("%d.%m.%Y")
        time_bg = dt_s.strftime("%H:%M")
    except Exception:
        date_bg = ""
        time_bg = ""

    min_str = ""
    if elapsed is not None:
        min_str = f"{elapsed}+{extra_min}'" if extra_min else f"{elapsed}'"

    recent_events = []
    for e in evs[-6:]:
        ev_t = (e.get("time") or {}).get("elapsed", "")
        ev_type = e.get("type", "")
        ev_det = e.get("detail", "")
        pl = (e.get("player") or {}).get("name", "")
        t_side = (e.get("team") or {}).get("name", "")
        type_bg = "Гол" if ev_type == "Goal" else ("Картон" if ev_type == "Card" else ("Смяна" if ev_type == "subst" else ev_type))
        recent_events.append({
            "minute": f"{ev_t}'" if ev_t else "",
            "type": ev_type,
            "type_bg": type_bg,
            "detail": ev_det,
            "player": pl,
            "team": _translate_team(t_side, team_bg_map),
        })

    return {
        "fixture_id": fx.get("id"),
        "is_live": short_st in ("1H", "HT", "2H", "ET", "BT", "P", "LIVE", "INT"),
        "status_short": short_st,
        "status_bg": STATUS_BG_MAP.get(short_st, st.get("long", short_st)),
        "elapsed": elapsed,
        "minute_str": min_str,
        "date_bg": date_bg,
        "time_bg": time_bg,
        "kickoff_iso": dt_iso,
        "referee": fx.get("referee") or "",
        "venue_name": (fx.get("venue") or {}).get("name") or "",
        "city": (fx.get("venue") or {}).get("city") or "",
        "league_id": lg.get("id"),
        "league_bg": lg_bg,
        "country_bg": country_bg,
        "round": lg.get("round") or "",
        "home_en": home_en,
        "away_en": away_en,
        "home_bg": home_bg,
        "away_bg": away_bg,
        "home_logo": (tm.get("home") or {}).get("logo") or "",
        "away_logo": (tm.get("away") or {}).get("logo") or "",
        "goals_home": gl.get("home"),
        "goals_away": gl.get("away"),
        "halftime_score": f"{(sc.get('halftime') or {}).get('home') if (sc.get('halftime') or {}).get('home') is not None else '-'} : {(sc.get('halftime') or {}).get('away') if (sc.get('halftime') or {}).get('away') is not None else '-'}",
        "label_bg": f"{home_bg} – {away_bg}",
        "events": recent_events,
    }


async def fetch_live_matches(team_bg_map: Dict[str, str], force_refresh: bool = False) -> Dict[str, Any]:
    """Fetch all currently live matches worldwide from API-Football (cached 120s unless force_refresh)."""
    raw = await apifootball_client.get_cached(
        "/fixtures",
        params={"live": "all"},
        ttl_sec=120,
        force_refresh=force_refresh,
    )
    items = [format_fixture_card(x, team_bg_map) for x in (raw.get("response") or [])]

    # Prioritize UEFA / Top European / Bulgarian leagues at the top of the live board
    top_leagues = {
        "УЕФА Лига на нациите": 0,
        "Шампионска лига": 1,
        "Лига Европа": 2,
        "Лига на конференциите": 3,
        "Първа лига (България)": 4,
        "Първа професионална лига": 4,
        "Висша лига": 5,
        "Ла Лига": 6,
        "Серия А": 7,
        "Бундеслига": 8,
        "Лига 1": 9,
        "Световни квалификации (УЕФА)": 10,
        "Международни контроли": 11,
    }
    priority_countries = {"България", "Европа", "Англия", "Испания", "Италия", "Германия", "Франция", "Нидерландия", "Португалия"}
    items.sort(
        key=lambda m: (
            top_leagues.get(m["league_bg"], 20 if m["country_bg"] in priority_countries else 50),
            m["country_bg"],
            m["league_bg"],
        )
    )
    return {
        "ok": True,
        "count": len(items),
        "matches": items,
        "quota": apifootball_client.quota_info,
        "updated_at": datetime.now(SOFIA_TZ).strftime("%H:%M:%S ч."),
    }


def _extract_prematch_odds(odds_resp: Dict[str, Any]) -> Dict[str, Any]:
    """Extract Pinnacle, Local (Betano/1xBet), Soft (Bet365/William Hill), and Reference (Betfair/Marathonbet) odds."""
    resp_list = odds_resp.get("response") or []
    if not resp_list:
        return {}
    bookmakers = resp_list[0].get("bookmakers") or []
    extracted_1x2: Dict[str, Dict[str, Any]] = {}
    secondary: Dict[str, Any] = {}

    for bm in bookmakers:
        b_name = bm.get("name", "")
        bets = bm.get("bets") or []

        # Bet ID 1 = Match Winner (1X2)
        mw = next((b for b in bets if b.get("id") == 1 or b.get("name") == "Match Winner"), None)
        if mw:
            vals = {v.get("value"): v.get("odd") for v in (mw.get("values") or [])}
            if vals.get("Home") and vals.get("Draw") and vals.get("Away"):
                extracted_1x2[b_name] = {
                    "name": b_name,
                    "k1": round(float(vals["Home"]), 2),
                    "kx": round(float(vals["Draw"]), 2),
                    "k2": round(float(vals["Away"]), 2),
                }

        # Secondary markets from Pinnacle or Bet365
        if b_name in ("Pinnacle", "Bet365", "Betano", "Marathonbet"):
            for bet in bets:
                bid = bet.get("id")
                bvals = bet.get("values") or []
                # Goals Over/Under (id=5)
                if bid == 5:
                    for v in bvals:
                        val_lbl = str(v.get("value", ""))
                        odd_f = float(v.get("odd", 0) or 0)
                        if odd_f <= 1.02:
                            continue
                        if val_lbl == "Over 2.5" and (b_name == "Betano" or "over_25" not in secondary):
                            secondary["over_25"] = round(odd_f, 2)
                        elif val_lbl == "Under 2.5" and (b_name == "Betano" or "under_25" not in secondary):
                            secondary["under_25"] = round(odd_f, 2)
                        elif val_lbl == "Over 1.5" and "over_15" not in secondary:
                            secondary["over_15"] = round(odd_f, 2)
                        elif val_lbl in ("Over 2.25", "Over 2.5", "Over 2.75", "Over 3.0") and b_name == "Pinnacle":
                            line_num = float(val_lbl.replace("Over ", ""))
                            if 1.72 <= odd_f <= 2.18:
                                secondary["pinnacle_asian_total_line"] = line_num
                                secondary["pinnacle_asian_total_odds"] = round(odd_f, 2)
                # Both Teams Score (id=8)
                elif bid == 8:
                    for v in bvals:
                        if v.get("value") == "Yes" and "btts_yes" not in secondary:
                            secondary["btts_yes"] = round(float(v["odd"]), 2)
                        elif v.get("value") == "No" and "btts_no" not in secondary:
                            secondary["btts_no"] = round(float(v["odd"]), 2)
                # Double Chance (id=12)
                elif bid == 12 and b_name in ("Bet365", "Betano", "William Hill"):
                    for v in bvals:
                        if v.get("value") == "Home/Draw":
                            secondary["retail_dc_1x"] = round(float(v["odd"]), 2)
                        elif v.get("value") == "Draw/Away":
                            secondary["retail_dc_x2"] = round(float(v["odd"]), 2)
                        elif v.get("value") == "Home/Away":
                            secondary["retail_dc_12"] = round(float(v["odd"]), 2)

    return {"books_1x2": extracted_1x2, "secondary": secondary}


def _extract_live_odds(live_odds_resp: Dict[str, Any]) -> Dict[str, Any]:
    """Extract live in-play 1X2, Over/Under, Asian Handicap, and Corners from /odds/live."""
    resp_list = live_odds_resp.get("response") or []
    if not resp_list:
        return {}
    r0 = resp_list[0]
    markets = r0.get("odds") or []
    out: Dict[str, Any] = {"markets_summary": []}

    for m in markets:
        m_name = m.get("name", "")
        vals = [v for v in (m.get("values") or []) if not v.get("suspended")]
        if not vals:
            continue
        if m_name in ("Fulltime Result", "Match Winner", "1x2"):
            vmap = {v.get("value"): v.get("odd") for v in vals}
            if vmap.get("Home") and vmap.get("Draw") and vmap.get("Away"):
                out["live_1x2"] = {
                    "k1": round(float(vmap["Home"]), 2),
                    "kx": round(float(vmap["Draw"]), 2),
                    "k2": round(float(vmap["Away"]), 2),
                }
        elif m_name in ("Over/Under Line", "Match Goals", "Asian Goal Line"):
            main_vals = [v for v in vals if v.get("main")] or vals[:4]
            out["live_goals_line"] = [
                {"value": v.get("value"), "line": v.get("handicap"), "odd": round(float(v.get("odd", 0)), 2)}
                for v in main_vals[:4]
                if v.get("odd")
            ]
        elif m_name == "Asian Handicap":
            main_vals = [v for v in vals if v.get("main")] or vals[:4]
            out["live_asian_handicap"] = [
                {"value": v.get("value"), "line": v.get("handicap"), "odd": round(float(v.get("odd", 0)), 2)}
                for v in main_vals[:4]
                if v.get("odd")
            ]
        elif m_name == "Match Corners":
            out["live_corners"] = [
                {"value": v.get("value"), "line": v.get("handicap"), "odd": round(float(v.get("odd", 0)), 2)}
                for v in vals[:4]
                if v.get("odd")
            ]

    return out


async def fetch_fixture_deep_bundle(
    fixture_id: int,
    team_bg_map: Dict[str, str],
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """
    Fetch complete real-time & pre-match intelligence for a specific fixture_id:
    - /fixtures?id={id} (score, minute, referee, venue, official lineups, live statistics, events)
    - /odds?fixture={id} (real Pinnacle, Betano, Bet365, Betfair pre-match lines)
    - /odds/live?fixture={id} (if match is currently live)
    - /predictions?fixture={id} (Poisson comparison, H2H, season stats)
    """
    fx_raw = await apifootball_client.get_cached(
        "/fixtures",
        params={"id": int(fixture_id)},
        ttl_sec=90,
        force_refresh=force_refresh,
    )
    resp_arr = fx_raw.get("response") or []
    if not resp_arr:
        return {"found": False}

    item = resp_arr[0]
    card = format_fixture_card(item, team_bg_map)

    # Parse official lineups
    lineups_out = []
    for lu in item.get("lineups") or []:
        t_name = _translate_team((lu.get("team") or {}).get("name", ""), team_bg_map)
        coach_name = (lu.get("coach") or {}).get("name") or ""
        formation = lu.get("formation") or ""
        starters = [
            f"{(p.get('player') or {}).get('number', '')} {(p.get('player') or {}).get('name', '')} ({(p.get('player') or {}).get('pos', '')})".strip()
            for p in (lu.get("startXI") or [])
        ]
        subs = [
            (p.get("player") or {}).get("name", "")
            for p in (lu.get("substitutes") or [])[:7]
        ]
        lineups_out.append({
            "team_bg": t_name,
            "coach": coach_name,
            "formation": formation,
            "startXI": starters,
            "substitutes": subs,
        })

    # Parse live / match statistics
    stats_out = []
    raw_stats = item.get("statistics") or []
    if len(raw_stats) == 2:
        s_home = {x.get("type"): x.get("value") for x in (raw_stats[0].get("statistics") or [])}
        s_away = {x.get("type"): x.get("value") for x in (raw_stats[1].get("statistics") or [])}
        for k_en, label_bg in STAT_TYPE_BG_MAP.items():
            if k_en in s_home or k_en in s_away:
                stats_out.append({
                    "type_en": k_en,
                    "label_bg": label_bg,
                    "home": s_home.get(k_en) if s_home.get(k_en) is not None else 0,
                    "away": s_away.get(k_en) if s_away.get(k_en) is not None else 0,
                })

    async def fetch_live_odds() -> Dict[str, Any]:
        # Optional extra: a failure leaves live odds empty instead of failing the bundle.
        if not card["is_live"]:
            return {}
        try:
            lo_raw = await apifootball_client.get_cached(
                "/odds/live",
                params={"fixture": int(fixture_id)},
                ttl_sec=90,
                force_refresh=force_refresh,
            )
            return _extract_live_odds(lo_raw)
        except Exception:
            return {}

    # Pre-match odds, predictions (both TTL 2 hours: they never change once kicked off) and live
    # odds need only the fixture id, so they are requested together: the same calls, so no extra
    # quota, in one round trip instead of up to three.
    pre_odds_raw, pred_raw, live_odds_parsed = await asyncio.gather(
        apifootball_client.get_cached("/odds", params={"fixture": int(fixture_id)}, ttl_sec=7200),
        apifootball_client.get_cached("/predictions", params={"fixture": int(fixture_id)}, ttl_sec=7200),
        fetch_live_odds(),
    )

    pre_odds_parsed = _extract_prematch_odds(pre_odds_raw)

    # Parse predictions & H2H summary
    pred_summary = {}
    pred_arr = pred_raw.get("response") or []
    if pred_arr:
        p0 = pred_arr[0]
        pr = p0.get("predictions") or {}
        comp = p0.get("comparison") or {}
        h2h_list = []
        for h in (p0.get("h2h") or [])[:5]:
            h_dt = ((h.get("fixture") or {}).get("date") or "")[:10]
            ht = (h.get("teams") or {}).get("home", {}).get("name", "")
            at = (h.get("teams") or {}).get("away", {}).get("name", "")
            hg = (h.get("goals") or {}).get("home")
            ag = (h.get("goals") or {}).get("away")
            h2h_list.append(f"{h_dt}: {_translate_team(ht, team_bg_map)} {hg}:{ag} {_translate_team(at, team_bg_map)}")

        pred_summary = {
            "advice": pr.get("advice"),
            "percent": pr.get("percent"),
            "comparison": comp,
            "h2h_recent": h2h_list,
        }

    return {
        "found": True,
        "card": card,
        "lineups_confirmed": len(lineups_out) == 2 and len(lineups_out[0]["startXI"]) >= 11,
        "lineups": lineups_out,
        "statistics": stats_out,
        "prematch_odds": pre_odds_parsed,
        "live_odds": live_odds_parsed,
        "predictions": pred_summary,
        "quota": apifootball_client.quota_info,
    }


async def find_fixture_by_teams(
    home_en: str,
    away_en: str,
    team_bg_map: Dict[str, str],
) -> Optional[int]:
    """
    Look up a fixture_id in:
    1) Currently live matches (/fixtures?live=all — cached)
    2) Today's fixtures (/fixtures?date=YYYY-MM-DD — cached 30 min)
    3) Tomorrow's fixtures (/fixtures?date=YYYY-MM-DD — cached 30 min)
    """
    h_low = home_en.lower().strip()
    a_low = away_en.lower().strip()

    def matches_pair(item_raw: Dict[str, Any]) -> bool:
        tm = item_raw.get("teams") or {}
        n1 = ((tm.get("home") or {}).get("name") or "").lower()
        n2 = ((tm.get("away") or {}).get("name") or "").lower()
        if not n1 or not n2:
            return False

        def tok_hit(target: str, cand: str) -> bool:
            if target in cand or cand in target:
                return True
            toks = [t for t in target.replace("-", " ").split() if len(t) > 3 and t not in ("united", "city", "club", "real", "fyr")]
            return any(t in cand for t in toks)

        return (tok_hit(h_low, n1) and tok_hit(a_low, n2)) or (tok_hit(h_low, n2) and tok_hit(a_low, n1))

    # 1. Check live matches first
    try:
        live_raw = await apifootball_client.get_cached("/fixtures", params={"live": "all"}, ttl_sec=120)
        for it in live_raw.get("response") or []:
            if matches_pair(it):
                return (it.get("fixture") or {}).get("id")
    except Exception:
        pass

    # 2. Check today & tomorrow in Sofia timezone
    now_s = datetime.now(SOFIA_TZ)
    for day_offset in (0, 1):
        d_str = (now_s + timedelta(days=day_offset)).strftime("%Y-%m-%d")
        try:
            day_raw = await apifootball_client.get_cached("/fixtures", params={"date": d_str}, ttl_sec=1800)
            for it in day_raw.get("response") or []:
                if matches_pair(it):
                    return (it.get("fixture") or {}).get("id")
        except Exception:
            pass

    return None
