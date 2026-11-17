import asyncio
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List, Optional
import httpx
import requests
from bs4 import BeautifulSoup
from api_football import find_fixture_by_teams, fetch_fixture_deep_bundle

SOFIA_TZ_OFFSET = timedelta(hours=2)  # EET (UTC+2 in November)

LEAGUES_CONFIG = [
    ("uefa.nations", "УЕФА Лига на нациите"),
    ("eng.1", "Висша лига (Англия)"),
    ("esp.1", "Ла Лига (Испания)"),
    ("ita.1", "Серия А (Италия)"),
    ("ger.1", "Бундеслига (Германия)"),
    ("uefa.champions", "Шампионска лига"),
    ("fra.1", "Лига 1 (Франция)"),
    ("uefa.europa", "Лига Европа"),
    ("uefa.europa.conf", "Лига на конференциите"),
    ("fifa.friendly", "Международна контрола"),
    ("ned.1", "Ередивизи (Нидерландия)"),
    ("por.1", "Примейра лига (Португалия)"),
    ("tur.1", "Суперлига (Турция)"),
]

TEAM_BG_MAP = {
    "Germany": "Германия",
    "Netherlands": "Нидерландия",
    "Greece": "Гърция",
    "Serbia": "Сърбия",
    "Switzerland": "Швейцария",
    "Scotland": "Шотландия",
    "North Macedonia": "Северна Македония",
    "Slovenia": "Словения",
    "Denmark": "Дания",
    "Norway": "Норвегия",
    "Wales": "Уелс",
    "Portugal": "Португалия",
    "Poland": "Полша",
    "Sweden": "Швеция",
    "Bosnia-Herzegovina": "Босна и Херцеговина",
    "Bosnia and Herzegovina": "Босна и Херцеговина",
    "Romania": "Румъния",
    "Ukraine": "Украйна",
    "Georgia": "Грузия",
    "Hungary": "Унгария",
    "Northern Ireland": "Северна Ирландия",
    "Republic of Ireland": "Република Ирландия",
    "Kosovo": "Косово",
    "Israel": "Израел",
    "Austria": "Австрия",
    "Bulgaria": "България",
    "Estonia": "Естония",
    "Manchester City": "Манчестър Сити",
    "Fulham": "Фулъм",
    "Chelsea": "Челси",
    "Leeds United": "Лийдс Юнайтед",
    "Arsenal": "Арсенал",
    "Borussia Dortmund": "Борусия Дортмунд",
    "Bayern Munich": "Байерн Мюнхен",
    "FC Cologne": "Кьолн",
    "Napoli": "Наполи",
    "Torino": "Торино",
    "AS Roma": "Рома",
    "Parma": "Парма",
    "Lazio": "Лацио",
    "Lecce": "Лече",
    "Aston Villa": "Астън Вила",
    "Galatasaray": "Галатасарай",
    "Liverpool": "Ливърпул",
    "Manchester United": "Манчестър Юнайтед",
    "Real Madrid": "Реал Мадрид",
    "Barcelona": "Барселона",
    "Athletic Club": "Атлетик Билбао",
    "Espanyol": "Еспаньол",
    "AFC Bournemouth": "Борнемут",
    "Nottingham Forest": "Нотингам Форест",
    "Sunderland": "Съндърланд",
    "Gibraltar": "Гибралтар",
    "Malta": "Малта",
    "Como": "Комо",
    "Cagliari": "Каляри",
    "Le Havre AC": "Льо Авър",
    "Troyes": "Троа",
    "Bodo/Glimt": "Будьо/Глимт",
    "LASK Linz": "ЛАСК Линц",
    "AEK Athens": "АЕК Атина",
    "Besiktas": "Бешикташ",
    "Hapoel Be'er Sheva": "Апоел Беер Шева",
    "Kairat Almaty": "Кайрат Алмати",
    "Mjällby AIF": "Мялби",
    "Internazionale": "Интер Милано",
    "AC Milan": "Милан",
    "Juventus": "Ювентус",
    "Paris Saint-Germain": "Пари Сен Жермен",
    "Atletico Madrid": "Атлетико Мадрид",
    "Tottenham Hotspur": "Тотнъм",
    "Newcastle United": "Нюкасъл",
}

WMO_WEATHER_BG = {
    0: "Ясно небе, без валежи",
    1: "Предимно ясно, без валежи",
    2: "Разкъсана облачност, без валежи",
    3: "Плътна облачност, сух терен",
    45: "Мъгла и намалена видимост",
    48: "Гъста мъгла със слана",
    51: "Слаб ръмеж (хлъзгав тревен килим)",
    53: "Умерен ръмеж",
    55: "Гъст ръмеж",
    61: "Слаб дъжд (бърз и мокър терен)",
    63: "Умерен дъжд (тежък терен)",
    65: "Силен проливен дъжд",
    71: "Слаб снеговалеж",
    73: "Умерен снеговалеж",
    75: "Обилен снеговалеж",
    80: "Краткотрайни превалявания от дъжд",
    81: "Умерени дъждовни превалявания",
    95: "Гръмотевична буря",
}


def american_to_decimal(ml: Any) -> Optional[float]:
    try:
        val = float(ml)
        if val == 0:
            return None
        if val > 0:
            return round(1.0 + val / 100.0, 2)
        return round(1.0 + 100.0 / abs(val), 2)
    except Exception:
        return None


def translate_team_bg(name_en: str) -> str:
    return TEAM_BG_MAP.get(name_en, name_en)


# Verified static CDN team crest IDs (media.api-sports.io — 0 API quota consumed)
STATIC_TEAM_CREST_IDS: Dict[str, int] = {
    # Bulgarian First League & National Team
    "levski": 646, "левски": 646,
    "cska sofia": 853, "цска": 853, "цска софия": 853,
    "cska 1948": 1426, "цска 1948": 1426,
    "ludogorets": 566, "лудогорец": 566,
    "botev plovdiv": 634, "ботев пловдив": 634, "ботев": 634,
    "cherno more": 851, "черно море": 851,
    "lokomotiv plovdiv": 858, "локомотив пловдив": 858,
    "lokomotiv sofia": 1416, "локомотив софия": 1416,
    "slavia sofia": 854, "славия": 854, "славия софия": 854,
    "beroe": 857, "берое": 857,
    "arda": 1430, "арда": 1430,
    "spartak varna": 4660, "спартак варна": 4660,
    "botev vratsa": 859, "ботев враца": 859,
    "krumovgrad": 17306, "крумовград": 17306,
    "bulgaria": 1103, "българия": 1103,
    # European Elite Clubs
    "arsenal": 42, "арсенал": 42,
    "borussia dortmund": 165, "dortmund": 165, "борусия дортмунд": 165, "дортмунд": 165,
    "manchester city": 50, "манчестър сити": 50,
    "fulham": 36, "фулъм": 36,
    "chelsea": 49, "челси": 49,
    "liverpool": 40, "ливърпул": 40,
    "manchester united": 33, "манчестър юнайтед": 33,
    "tottenham": 47, "тотнъм": 47,
    "newcastle": 34, "нюкасъл": 34,
    "aston villa": 66, "астън вила": 66,
    "real madrid": 541, "реал мадрид": 541,
    "barcelona": 529, "барселона": 529,
    "atletico madrid": 530, "атлетико мадрид": 530,
    "athletic club": 531, "атлетик билбао": 531,
    "bayern munich": 157, "bayern": 157, "байерн": 157, "байерн мюнхен": 157,
    "bayer leverkusen": 168, "леверкузен": 168,
    "inter": 505, "internazionale": 505, "интер": 505, "интер милано": 505,
    "ac milan": 489, "milan": 489, "милан": 489,
    "juventus": 496, "ювентус": 496,
    "napoli": 492, "наполи": 492,
    "roma": 497, "as roma": 497, "рома": 497,
    "lazio": 487, "лацио": 487,
    "atalanta": 499, "аталанта": 499,
    "paris saint-germain": 85, "psg": 85, "псж": 85, "пари сен жермен": 85,
    "benfica": 211, "бенфика": 211,
    "porto": 212, "порто": 212,
    "sporting cp": 228, "спортинг": 228,
    "ajax": 194, "аякс": 194,
    "psv": 197, "псв": 197,
    "galatasaray": 645, "галатасарай": 645,
    "fenerbahce": 611, "фенербахче": 611,
    "besiktas": 549, "бешикташ": 549,
    # Major National Teams
    "germany": 25, "германия": 25,
    "netherlands": 1118, "нидерландия": 1118,
    "france": 2, "франция": 2,
    "spain": 9, "испания": 9,
    "england": 10, "англия": 10,
    "italy": 768, "италия": 768,
    "portugal": 27, "португалия": 27,
    "wales": 767, "уелс": 767,
    "denmark": 21, "дания": 21,
    "norway": 1090, "норвегия": 1090,
    "greece": 1117, "гърция": 1117,
    "serbia": 14, "сърбия": 14,
    "switzerland": 15, "швейцария": 15,
    "scotland": 1108, "шотландия": 1108,
    "croatia": 3, "хърватия": 3,
    "belgium": 1, "белгия": 1,
    "austria": 775, "австрия": 775,
    "poland": 24, "полша": 24,
    "sweden": 5, "швеция": 5,
    "ukraine": 772, "украйна": 772,
    "romania": 774, "румъния": 774,
    "turkey": 777, "турция": 777,
    "brazil": 6, "бразилия": 6,
    "argentina": 26, "аржентина": 26,
}


def resolve_team_crest(name_en: str = "", name_bg: str = "") -> str:
    """Resolve official team crest URL from static CDN with zero API quota."""
    for candidate in (name_en, name_bg):
        low = (candidate or "").strip().lower()
        if not low:
            continue
        if low in STATIC_TEAM_CREST_IDS:
            return f"https://media.api-sports.io/football/teams/{STATIC_TEAM_CREST_IDS[low]}.png"
        for k, tid in STATIC_TEAM_CREST_IDS.items():
            if len(k) >= 4 and (k in low or low in k):
                return f"https://media.api-sports.io/football/teams/{tid}.png"
    return ""


def _extract_espn_team_logo(comp_obj: Dict[str, Any]) -> str:
    t = (comp_obj or {}).get("team") or {}
    if t.get("logo"):
        return str(t["logo"])
    logos = t.get("logos") or []
    if logos and isinstance(logos[0], dict) and logos[0].get("href"):
        return str(logos[0]["href"])
    return ""


def format_sofia_datetime(iso_str: str) -> Dict[str, str]:
    try:
        dt_utc = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        dt_sofia = dt_utc.astimezone(timezone(SOFIA_TZ_OFFSET))
        return {
            "date_bg": dt_sofia.strftime("%d.%m.%Y"),
            "time_bg": dt_sofia.strftime("%H:%M"),
            "iso_sofia": dt_sofia.isoformat(),
        }
    except Exception:
        now_s = datetime.now(timezone(SOFIA_TZ_OFFSET))
        return {
            "date_bg": now_s.strftime("%d.%m.%Y"),
            "time_bg": "21:45",
            "iso_sofia": now_s.isoformat(),
        }


async def fetch_upcoming_fixtures(limit: int = 12) -> List[Dict[str, Any]]:
    """Fetch real scheduled upcoming matches from ESPN across major competitions."""
    now_utc = datetime.now(timezone.utc)
    tomorrow_str = (now_utc + timedelta(days=1)).strftime("%Y%m%d")
    fixtures: List[Dict[str, Any]] = []

    urls_and_meta = []
    # Default scoreboard for each major league (automatically returns next scheduled matchweek!)
    for slug, league_bg in LEAGUES_CONFIG[:9]:
        urls_and_meta.append((slug, league_bg, f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard"))
    # Also explicitly fetch tomorrow's UEFA Nations League matches
    urls_and_meta.append((
        "uefa.nations",
        "УЕФА Лига на нациите",
        f"https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.nations/scoreboard?dates={tomorrow_str}",
    ))

    async with httpx.AsyncClient(follow_redirects=True, timeout=8.0) as client:
        tasks = [client.get(u) for _, _, u in urls_and_meta]
        responses = await asyncio.gather(*tasks, return_exceptions=True)

    for (slug, league_bg, _), resp in zip(urls_and_meta, responses):
        if isinstance(resp, Exception) or resp.status_code != 200:
            continue
        data = resp.json()
        for ev in data.get("events", []):
            st_name = ev.get("status", {}).get("type", {}).get("name", "")
            if st_name != "STATUS_SCHEDULED":
                continue
            comp = (ev.get("competitions") or [{}])[0]
            competitors = comp.get("competitors", [])
            home_c = next((c for c in competitors if c.get("homeAway") == "home"), None)
            away_c = next((c for c in competitors if c.get("homeAway") == "away"), None)
            if not home_c or not away_c:
                continue
            home_en = home_c.get("team", {}).get("displayName", "")
            away_en = away_c.get("team", {}).get("displayName", "")
            home_bg = translate_team_bg(home_en)
            away_bg = translate_team_bg(away_en)
            home_logo = _extract_espn_team_logo(home_c) or resolve_team_crest(home_en, home_bg)
            away_logo = _extract_espn_team_logo(away_c) or resolve_team_crest(away_en, away_bg)
            dt_info = format_sofia_datetime(ev.get("date", ""))
            venue = comp.get("venue", {}).get("fullName", "")
            city = comp.get("venue", {}).get("address", {}).get("city", "")

            fixtures.append({
                "id": ev.get("id"),
                "league_slug": slug,
                "league_bg": league_bg,
                "home_en": home_en,
                "away_en": away_en,
                "home_bg": home_bg,
                "away_bg": away_bg,
                "home_logo": home_logo,
                "away_logo": away_logo,
                "label_bg": f"{home_bg} – {away_bg}",
                "date_bg": dt_info["date_bg"],
                "time_bg": dt_info["time_bg"],
                "kickoff_iso": ev.get("date", ""),
                "venue": venue,
                "city": city,
            })

    fixtures.sort(key=lambda x: x["kickoff_iso"])
    seen = set()
    by_league: Dict[str, List[Dict[str, Any]]] = {}
    for f in fixtures:
        key = f"{f['home_en']}_{f['away_en']}"
        if key not in seen:
            seen.add(key)
            by_league.setdefault(f["league_slug"], []).append(f)

    # Round-robin across competitions so the dashboard shows both tonight's internationals and club derbies
    diverse: List[Dict[str, Any]] = []
    for round_idx in range(6):
        for slug, _ in LEAGUES_CONFIG[:9]:
            bucket = by_league.get(slug, [])
            if round_idx < len(bucket):
                diverse.append(bucket[round_idx])
                if len(diverse) >= limit:
                    return diverse
    return diverse[:limit]


async def find_espn_match_details(home_en: str, away_en: str) -> Dict[str, Any]:
    """Search ESPN scoreboards for the target match and pull rich event summary if available."""
    now_utc = datetime.now(timezone.utc)
    tomorrow_str = (now_utc + timedelta(days=1)).strftime("%Y%m%d")
    day2_str = (now_utc + timedelta(days=2)).strftime("%Y%m%d")
    h_low = home_en.lower().strip()
    a_low = away_en.lower().strip()

    def name_matches(target: str, candidate: str) -> bool:
        c = candidate.lower()
        if not target or not c:
            return False
        if target in c or c in target:
            return True
        tokens_t = [t for t in target.replace("-", " ").split() if len(t) > 3 and t not in ("united", "city", "club", "real", "fc")]
        return any(tok in c for tok in tokens_t)

    urls_and_meta = []
    for slug, league_bg in LEAGUES_CONFIG:
        urls_and_meta.append((slug, league_bg, f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard"))
    for d_str in (tomorrow_str, day2_str):
        urls_and_meta.append((
            "uefa.nations",
            "УЕФА Лига на нациите",
            f"https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.nations/scoreboard?dates={d_str}",
        ))

    async with httpx.AsyncClient(follow_redirects=True, timeout=8.5) as client:
        tasks = [client.get(u) for _, _, u in urls_and_meta]
        responses = await asyncio.gather(*tasks, return_exceptions=True)

        matched_event = None
        matched_slug = None
        matched_league_bg = None

        for (slug, league_bg, _), resp in zip(urls_and_meta, responses):
            if isinstance(resp, Exception) or resp.status_code != 200:
                continue
            for ev in resp.json().get("events", []):
                comp = (ev.get("competitions") or [{}])[0]
                competitors = comp.get("competitors", [])
                if len(competitors) < 2:
                    continue
                names = [c.get("team", {}).get("displayName", "") for c in competitors]
                if (name_matches(h_low, names[0]) and name_matches(a_low, names[1])) or (
                    name_matches(h_low, names[1]) and name_matches(a_low, names[0])
                ):
                    matched_event = ev
                    matched_slug = slug
                    matched_league_bg = league_bg
                    break
            if matched_event:
                break

        if not matched_event or not matched_slug:
            return {"found": False}

        event_id = matched_event.get("id")
        sum_resp = await client.get(
            f"https://site.api.espn.com/apis/site/v2/sports/soccer/{matched_slug}/summary?event={event_id}"
        )
        if sum_resp.status_code != 200:
            return {"found": False}
        summary = sum_resp.json()

    comp = (matched_event.get("competitions") or [{}])[0]
    competitors = comp.get("competitors", [])
    home_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
    away_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[-1])

    game_info = summary.get("gameInfo", {})
    venue_obj = game_info.get("venue") or comp.get("venue") or {}
    officials = [off.get("fullName") or off.get("displayName") for off in game_info.get("officials", []) if off]

    standings_rows = []
    for grp in summary.get("standings", {}).get("groups", []):
        grp_header = grp.get("header", "")
        for idx, entry in enumerate(grp.get("standings", {}).get("entries", []), start=1):
            st_map = {s.get("name"): s.get("displayValue") for s in entry.get("stats", [])}
            gf = st_map.get("pointsFor", "0")
            ga = st_map.get("pointsAgainst", "0")
            gd = st_map.get("pointDifferential", "0")
            standings_rows.append({
                "pos": st_map.get("rank", str(idx)),
                "group": grp_header,
                "team": entry.get("team", ""),
                "gp": st_map.get("gamesPlayed", ""),
                "w": st_map.get("wins", ""),
                "d": st_map.get("ties", ""),
                "l": st_map.get("losses", ""),
                "gd_str": f"{gf}:{ga} ({gd})",
                "pts": st_map.get("points", ""),
            })

    odds_extracted = {}
    pcs = summary.get("pickcenter", [])
    if pcs:
        pc = pcs[0]
        k1 = american_to_decimal(pc.get("homeTeamOdds", {}).get("moneyLine"))
        kx = american_to_decimal((pc.get("drawOdds") or {}).get("moneyLine"))
        k2 = american_to_decimal(pc.get("awayTeamOdds", {}).get("moneyLine"))
        ou_line = pc.get("overUnder")
        over_odd = american_to_decimal(pc.get("overOdds"))
        under_odd = american_to_decimal(pc.get("underOdds"))
        if k1 and kx and k2:
            odds_extracted = {
                "provider": pc.get("provider", {}).get("name", "DraftKings / ESPN"),
                "k1": k1,
                "kx": kx,
                "k2": k2,
                "over_under_line": ou_line,
                "over_odds": over_odd,
                "under_odds": under_odd,
            }

    recent_form = {}
    for lfg in summary.get("lastFiveGames", []):
        t_name = lfg.get("team", {}).get("displayName", "")
        evs = []
        for e in lfg.get("events", [])[:5]:
            res = e.get("gameResult", "")
            opp = e.get("opponent", {}).get("displayName", "")
            sc = e.get("score", "")
            dt_short = (e.get("gameDate") or "")[:10]
            evs.append(f"{dt_short}: {res} ({sc} vs {opp})")
        if t_name:
            recent_form[t_name] = evs

    team_stats_espn = {}
    for bt in summary.get("boxscore", {}).get("teams", []):
        tn = bt.get("team", {}).get("displayName", "")
        if tn:
            team_stats_espn[tn] = {
                st.get("name"): st.get("displayValue")
                for st in bt.get("statistics", [])
                if st.get("name")
            }

    team_leaders_espn = {}
    for ld in summary.get("leaders", []):
        tn = ld.get("team", {}).get("displayName", "")
        if not tn:
            continue
        cats = []
        for cat in ld.get("leaders", [])[:4]:
            c_name = cat.get("displayName") or cat.get("name") or ""
            players = [
                f"{a.get('athlete', {}).get('displayName', '')} ({a.get('displayValue', '')})"
                for a in cat.get("leaders", [])[:2]
                if a.get("athlete")
            ]
            if players:
                cats.append(f"{c_name}: {', '.join(players)}")
        team_leaders_espn[tn] = cats

    dt_sofia = format_sofia_datetime(matched_event.get("date", ""))

    return {
        "found": True,
        "event_id": event_id,
        "league_bg": matched_league_bg,
        "kickoff_iso": matched_event.get("date", ""),
        "date_bg": dt_sofia["date_bg"],
        "time_bg": dt_sofia["time_bg"],
        "home_en": home_c.get("team", {}).get("displayName", home_en),
        "away_en": away_c.get("team", {}).get("displayName", away_en),
        "home_logo": _extract_espn_team_logo(home_c) or resolve_team_crest(home_en, ""),
        "away_logo": _extract_espn_team_logo(away_c) or resolve_team_crest(away_en, ""),
        "home_form_str": home_c.get("form", ""),
        "away_form_str": away_c.get("form", ""),
        "venue_name": venue_obj.get("fullName", ""),
        "city": (venue_obj.get("address") or {}).get("city", ""),
        "country": (venue_obj.get("address") or {}).get("country", ""),
        "officials": officials,
        "standings": standings_rows[:8],
        "odds_espn": odds_extracted,
        "recent_games": recent_form,
        "team_stats": team_stats_espn,
        "team_leaders": team_leaders_espn,
    }


async def fetch_kickoff_weather(city: str, kickoff_iso: Optional[str] = None) -> Dict[str, Any]:
    """Fetch real weather forecast for the stadium city at kick-off from Open-Meteo."""
    if not city:
        return {}
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=7.0) as client:
            geo = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city, "count": 1, "language": "en"},
            )
            if geo.status_code != 200 or not geo.json().get("results"):
                return {}
            loc = geo.json()["results"][0]
            lat, lon = loc["latitude"], loc["longitude"]

            fc = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "hourly": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,wind_speed_10m,weather_code",
                    "forecast_days": 14,
                    "timezone": "UTC",
                },
            )
            if fc.status_code != 200:
                return {}
            hourly = fc.json().get("hourly", {})
            times = hourly.get("time", [])
            if not times:
                return {}

            target_idx = min(20, len(times) - 1)
            if kickoff_iso:
                try:
                    dt_u = datetime.fromisoformat(kickoff_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
                    prefix = dt_u.strftime("%Y-%m-%dT%H:00")
                    if prefix in times:
                        target_idx = times.index(prefix)
                except Exception:
                    pass

            w_code = int(hourly["weather_code"][target_idx])
            precip = float(hourly["precipitation"][target_idx])
            cond_bg = WMO_WEATHER_BG.get(w_code, "Променлива облачност")
            if precip > 0.2 and "дъжд" not in cond_bg.lower():
                cond_bg += f" ({precip:.1f} мм валежи)"
            elif precip <= 0.1 and "валежи" not in cond_bg.lower():
                cond_bg += ", без валежи (0.0 мм)"

            return {
                "city": loc.get("name", city),
                "temp_c": round(float(hourly["temperature_2m"][target_idx]), 1),
                "feels_like_c": round(float(hourly["apparent_temperature"][target_idx]), 1),
                "wind_kmh": round(float(hourly["wind_speed_10m"][target_idx]), 1),
                "humidity_pct": int(hourly["relative_humidity_2m"][target_idx]),
                "precipitation_mm": round(precip, 1),
                "condition_bg": cond_bg,
            }
    except Exception:
        return {}


def _sync_gnews_rss(query: str, lang: str = "en", max_items: int = 6) -> List[str]:
    try:
        params = (
            {"q": query, "hl": "bg", "gl": "BG", "ceid": "BG:bg"}
            if lang == "bg"
            else {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"}
        )
        resp = requests.get("https://news.google.com/rss/search", params=params, timeout=7.0)
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "xml")
        out = []
        for it in soup.find_all("item")[:max_items]:
            title = it.title.text.strip() if it.title else ""
            pub = it.pubDate.text.strip()[:16] if it.pubDate else ""
            if title:
                out.append(f"- [{pub}] {title}")
        return out
    except Exception:
        return []


def _sync_ddg_search(query: str, max_items: int = 4) -> List[str]:
    try:
        resp = requests.post(
            "https://lite.duckduckgo.com/lite/",
            data={"q": query},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6.0,
        )
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "lxml")
        snippets = []
        links = soup.select("a.result-link")
        descs = soup.select("td.result-snippet")
        for idx, link in enumerate(links[:max_items]):
            title = link.get_text(" ", strip=True)
            desc = descs[idx].get_text(" ", strip=True) if idx < len(descs) else ""
            if title or desc:
                snippets.append(f"- {title}: {desc[:180]}")
        return snippets
    except Exception:
        return []


async def gather_web_research(
    home_en: str,
    away_en: str,
    home_bg: str,
    away_bg: str,
    competition_hint: str = "",
    city_hint: str = "",
    fixture_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Executes Step 1 data gathering:
    - API-Football v3 (live score/minute, official confirmed lineups, referee, live stats, Pinnacle/Betano/Bet365/Live odds, H2H)
    - ESPN match, standings, recent form, venue & live sportsbook odds
    - Google News RSS (EN + BG) & DDG web search for previews, injuries, lineups, referee, xG & bookmaker odds
    - Open-Meteo hourly stadium weather forecast at kick-off
    """
    now_sofia = datetime.now(timezone(SOFIA_TZ_OFFSET))
    snapshot_ts = now_sofia.strftime("%d.%m.%Y, %H:%M ч. EET")

    q1 = f"{home_en} vs {away_en} lineup preview injuries referee"
    q2 = f"{home_en} vs {away_en} odds prediction betting tips xG"
    q3 = f"{home_bg} {away_bg} прогноза състави коефициенти"

    async def get_apifootball():
        try:
            fid = int(fixture_id) if fixture_id else await find_fixture_by_teams(home_en, away_en, TEAM_BG_MAP)
            if fid:
                return await fetch_fixture_deep_bundle(fid, TEAM_BG_MAP)
        except Exception:
            pass
        return {"found": False}

    af_task = asyncio.create_task(get_apifootball())
    espn_task = asyncio.create_task(find_espn_match_details(home_en, away_en))
    g1_task = asyncio.to_thread(_sync_gnews_rss, q1, "en", 6)
    g2_task = asyncio.to_thread(_sync_gnews_rss, q2, "en", 5)
    g3_task = asyncio.to_thread(_sync_gnews_rss, q3, "bg", 5)
    ddg_task = asyncio.to_thread(_sync_ddg_search, f"{home_en} vs {away_en} preview odds 2026", 4)

    af_data, espn_data, s1, s2, s3, s_ddg = await asyncio.gather(
        af_task, espn_task, g1_task, g2_task, g3_task, ddg_task
    )

    af_card = af_data.get("card") or {}
    city_for_weather = af_card.get("city") or espn_data.get("city") or city_hint or ""
    kickoff_iso = af_card.get("kickoff_iso") or espn_data.get("kickoff_iso") or None
    weather_data = await fetch_kickoff_weather(city_for_weather, kickoff_iso) if city_for_weather else {}

    return {
        "snapshot_timestamp": snapshot_ts,
        "apifootball": af_data,
        "espn": espn_data,
        "weather": weather_data,
        "web_snippets": {
            "preview_lineups_referee": (s1 + s_ddg)[:8],
            "odds_xg_models": s2[:5],
            "bulgarian_market": s3[:5],
        },
    }
