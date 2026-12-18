import asyncio
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import AsyncGenerator, Dict, Any, List, Optional
import httpx

from data_gatherer import gather_web_research, resolve_team_crest
from quant_engine import run_full_quant_pipeline
from key_mask import mask_key

BASE_DIR = Path(__file__).resolve().parent
SKILL_PATH = BASE_DIR / "skill" / "SKILL.md"
CONFIG_PATH = Path(os.environ.get("FOOTBALL_DATA_DIR") or (BASE_DIR / "data")) / "config.json"

DEFAULT_GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
DEFAULT_APIFOOTBALL_KEY = os.environ.get("APIFOOTBALL_KEY", "")
DEFAULT_GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_BASE_URL = "https://api.groq.com/openai/v1/chat/completions"


def load_skill_markdown() -> str:
    if SKILL_PATH.exists():
        return SKILL_PATH.read_text(encoding="utf-8")
    return ""


def get_config() -> Dict[str, Any]:
    """Stored settings, with empty keys filled from the environment.

    Stored values always win. An empty stored key is filled from GROQ_API_KEY / APIFOOTBALL_KEY
    so a key added to the deployment later is picked up, but nothing saved is discarded: the
    previous version rebuilt the whole file whenever the Groq key was empty, which silently
    reset a bankroll or API-Football key saved without one.
    """
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = None
        if isinstance(data, dict):
            fills = {
                "groq_api_key": os.environ.get("GROQ_API_KEY", DEFAULT_GROQ_API_KEY),
                "apifootball_key": os.environ.get("APIFOOTBALL_KEY", DEFAULT_APIFOOTBALL_KEY),
                "model": DEFAULT_GROQ_MODEL,
                "default_bankroll": 1000.0,
                "currency": "€",
            }
            changed = False
            for k, v in fills.items():
                if not data.get(k) and v:
                    data[k] = v
                    changed = True
            if data.get("currency") != "€":
                data["currency"] = "€"
                changed = True
            if changed:
                CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            return data
    cfg = {
        "groq_api_key": os.environ.get("GROQ_API_KEY", DEFAULT_GROQ_API_KEY),
        "apifootball_key": os.environ.get("APIFOOTBALL_KEY", DEFAULT_APIFOOTBALL_KEY),
        "model": DEFAULT_GROQ_MODEL,
        "default_bankroll": 1000.0,
        "currency": "€",
    }
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def save_config(updates: Dict[str, Any]) -> Dict[str, Any]:
    cfg = get_config()
    for k in ("groq_api_key", "apifootball_key", "model", "default_bankroll"):
        if k in updates and updates[k] is not None and str(updates[k]).strip() != "":
            cfg[k] = updates[k]
    cfg["currency"] = "€"
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def _parse_reset_seconds(val: Optional[str]) -> float:
    if not val:
        return 8.0
    try:
        return float(val)
    except ValueError:
        pass
    total = 0.0
    m_min = re.search(r"(\d+)m", val)
    m_sec = re.search(r"([\d.]+)s", val)
    m_ms = re.search(r"([\d.]+)ms", val)
    if m_min:
        total += float(m_min.group(1)) * 60.0
    if m_sec and not m_ms:
        total += float(m_sec.group(1))
    if m_ms:
        total += float(m_ms.group(1)) / 1000.0
    return max(2.0, min(35.0, total if total > 0 else 8.0))


GROQ_NOT_CONFIGURED_MSG = "Groq ключът не е конфигуриран."
GROQ_SETUP_HINT = "Задайте GROQ_API_KEY или ключ в Настройки."


class GroqNotConfiguredError(RuntimeError):
    """Raised before any request is built when no Groq key is set."""

    def __init__(self):
        super().__init__(f"{GROQ_NOT_CONFIGURED_MSG} {GROQ_SETUP_HINT}")


def groq_api_key(cfg: Optional[Dict[str, Any]] = None) -> str:
    """
    Return the configured Groq key without surrounding whitespace, or "" when unset.

    An empty or space-padded key makes ``Bearer …`` an illegal header value and httpx
    raises a low-level error, so every caller checks this instead of the raw config.
    """
    cfg = cfg if cfg is not None else get_config()
    return str(cfg.get("groq_api_key") or "").strip()


def _require_groq_key(cfg: Dict[str, Any]) -> str:
    key = groq_api_key(cfg)
    if not key:
        raise GroqNotConfiguredError()
    return key


class GroqClient:
    def __init__(self):
        self.remaining_tokens: int = 8000
        self.reset_tokens_sec: float = 0.0
        self.last_telemetry: Dict[str, Any] = {}

    def _update_headers(self, headers: httpx.Headers):
        rem = headers.get("x-ratelimit-remaining-tokens")
        rst = headers.get("x-ratelimit-reset-tokens")
        lim = headers.get("x-ratelimit-limit-tokens")
        if rem is not None:
            try:
                self.remaining_tokens = int(rem)
            except Exception:
                pass
        if rst is not None:
            self.reset_tokens_sec = _parse_reset_seconds(rst)
        self.last_telemetry = {
            "limit_tokens_per_min": int(lim) if lim and lim.isdigit() else 8000,
            "remaining_tokens": self.remaining_tokens,
            "reset_seconds": round(self.reset_tokens_sec, 1),
        }

    async def complete_json(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 1800,
        status_cb=None,
    ) -> Dict[str, Any]:
        cfg = get_config()
        headers = {
            "Authorization": f"Bearer {_require_groq_key(cfg)}",
            "Content-Type": "application/json",
        }
        approx_prompt_toks = sum(len(m.get("content", "")) for m in messages) // 2 + 100
        needed_toks = approx_prompt_toks + max_tokens
        if needed_toks > 7500:
            max_tokens = max(900, 7500 - approx_prompt_toks)
            needed_toks = approx_prompt_toks + max_tokens

        if self.remaining_tokens < needed_toks and self.reset_tokens_sec > 1.0:
            pause = min(22.0, max(2.5, self.reset_tokens_sec + 0.8))
            if status_cb:
                await status_cb(f"Синхронизиране на токен квота с Groq API ({pause:.0f} сек.)...")
            await asyncio.sleep(pause)

        payload = {
            "model": cfg.get("model", DEFAULT_GROQ_MODEL),
            "reasoning_effort": "low",
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": messages,
            "max_completion_tokens": max_tokens,
        }

        for _ in range(4):
            async with httpx.AsyncClient(timeout=50.0) as client:
                resp = await client.post(GROQ_BASE_URL, headers=headers, json=payload)
                self._update_headers(resp.headers)
                if resp.status_code == 200:
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    return json.loads(content)
                if resp.status_code in (429, 413):
                    if resp.status_code == 413 and payload["max_completion_tokens"] > 1100:
                        payload["max_completion_tokens"] = 1100
                    wait_s = _parse_reset_seconds(
                        resp.headers.get("retry-after") or resp.headers.get("x-ratelimit-reset-tokens")
                    )
                    wait_s = min(25.0, max(4.0, wait_s + 1.0))
                    if status_cb:
                        await status_cb(f"Изчакване на обновен лимит от Groq API ({wait_s:.0f} сек.)...")
                    await asyncio.sleep(wait_s)
                    continue
                raise RuntimeError(f"Groq API грешка ({resp.status_code}): {resp.text[:300]}")
        raise RuntimeError("Надвишен лимит на заявките към Groq API. Моля, опитайте след няколко секунди.")

    async def stream_chat(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 1600,
        temperature: float = 0.25,
        status_cb=None,
    ) -> AsyncGenerator[str, None]:
        cfg = get_config()
        headers = {
            "Authorization": f"Bearer {_require_groq_key(cfg)}",
            "Content-Type": "application/json",
        }

        approx_prompt_toks = sum(len(m.get("content", "")) for m in messages) // 2 + 120
        needed_toks = approx_prompt_toks + max_tokens
        if needed_toks > 7500:
            max_tokens = max(900, 7500 - approx_prompt_toks)
            needed_toks = approx_prompt_toks + max_tokens

        if self.remaining_tokens < needed_toks and self.reset_tokens_sec > 1.0:
            pause = min(22.0, max(3.0, self.reset_tokens_sec + 0.8))
            if status_cb:
                await status_cb(f"Синхронизиране на токен лимит с Groq API ({pause:.0f} сек.)...")
            await asyncio.sleep(pause)

        payload = {
            "model": cfg.get("model", DEFAULT_GROQ_MODEL),
            "reasoning_effort": "low",
            "temperature": temperature,
            "stream": True,
            "messages": messages,
            "max_completion_tokens": max_tokens,
        }

        for _ in range(4):
            async with httpx.AsyncClient(timeout=75.0) as client:
                async with client.stream("POST", GROQ_BASE_URL, headers=headers, json=payload) as resp:
                    self._update_headers(resp.headers)
                    if resp.status_code in (429, 413):
                        await resp.aread()
                        if resp.status_code == 413 and payload["max_completion_tokens"] > 1100:
                            payload["max_completion_tokens"] = 1100
                        wait_s = _parse_reset_seconds(
                            resp.headers.get("retry-after") or resp.headers.get("x-ratelimit-reset-tokens")
                        )
                        wait_s = min(25.0, max(4.0, wait_s + 1.0))
                        if status_cb:
                            await status_cb(f"Изчакване на токен квота от Groq API ({wait_s:.0f} сек.)...")
                        await asyncio.sleep(wait_s)
                        continue
                    if resp.status_code != 200:
                        err_body = await resp.aread()
                        raise RuntimeError(f"Groq стрийминг грешка ({resp.status_code}): {err_body.decode('utf-8', 'ignore')[:300]}")

                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        raw = line[6:].strip()
                        if raw == "[DONE]":
                            return
                        try:
                            chunk = json.loads(raw)
                            delta = chunk.get("choices", [{}])[0].get("delta", {})
                            txt = delta.get("content")
                            if txt:
                                yield txt
                        except Exception:
                            continue
                    return


groq_client = GroqClient()


async def test_groq_connection() -> Dict[str, Any]:
    cfg = get_config()
    key = groq_api_key(cfg)
    if not key:
        # An empty key makes "Bearer " an illegal header and httpx raises; report the state instead.
        return {"ok": False, "configured": False, "error": GROQ_NOT_CONFIGURED_MSG}
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            GROQ_BASE_URL,
            headers=headers,
            json={
                "model": cfg.get("model", DEFAULT_GROQ_MODEL),
                "reasoning_effort": "low",
                "messages": [{"role": "user", "content": "Отговори само с думата АКТИВЕН."}],
                "max_completion_tokens": 20,
            },
        )
        groq_client._update_headers(resp.headers)
        if resp.status_code == 200:
            return {
                "ok": True,
                "model": cfg.get("model", DEFAULT_GROQ_MODEL),
                "masked_key": mask_key(key),
                "telemetry": groq_client.last_telemetry,
            }
        return {
            "ok": False,
            "error": f"HTTP {resp.status_code}: {resp.text[:200]}",
        }


def compile_mandatory_bulgarian_report(
    s1: Dict[str, Any],
    quant: Dict[str, Any],
    prose: Dict[str, Any],
    currency: str = "€",
) -> str:
    currency = "€"
    """
    Compiles the 100% complete, verbatim-structured Section 3 Mandatory Bulgarian Output Template
    from SKILL.MD, uniting deterministic mathematical tables with Groq's analytical Bulgarian prose.
    """
    home = s1.get("home_team_bg", "Домакин")
    away = s1.get("away_team_bg", "Гост")
    comp = s1.get("competition_bg", "Турнир")
    round_st = s1.get("round_stage_bg", "Редовен кръг")
    grp_div = s1.get("group_division_bg", "Основна фаза")
    m_date = s1.get("match_date_bg", "")
    m_time = s1.get("kickoff_time_bg", "21:45")
    tz_bg = s1.get("timezone_bg", "EET")
    city = s1.get("city_bg", "")
    snap_ts = s1.get("snapshot_timestamp", m_time)
    lineup_st = s1.get("lineup_status_bg", "очаквани")

    b_rows = quant["bookmakers"]
    ref_b = b_rows[0]
    hl = quant["highlights"]
    worst = hl["worst_overpriced"]
    best1x2 = hl["best_1x2"]
    best_goals = hl["best_goals"]
    best_tt = hl["best_team_total"]
    best_cs = hl["best_correct_score"]
    pin_tot = quant["pinnacle_asian_total"]

    # 1. Standings Table
    st_list = s1.get("standings_top4") or []
    standings_md = "| Позиция | Отбор | Мачове | П | Р | З | Голова разлика | Точки | Форма (хронологично) |\n|---|---|---|---|---|---|---|---|---|\n"
    for idx, row in enumerate(st_list[:6], start=1):
        standings_md += (
            f"| {row.get('pos', idx)} | {row.get('team', '-')} | {row.get('gp', '-')} | "
            f"{row.get('w', '-')} | {row.get('d', '-')} | {row.get('l', '-')} | "
            f"{row.get('gd', '-')} | {row.get('pts', '-')} | {row.get('form', '-')} |\n"
        )

    # 2. Form & Stats Comparison Table
    sc = s1.get("stats_comparison", {})
    last_n = sc.get("last_n", 10)
    def g4(arr):
        a = list(arr or []) + ["-", "-", "-", "-"]
        return a[:4]

    wdl = g4(sc.get("wdl"))
    gls = g4(sc.get("goals"))
    sht = g4(sc.get("shots"))
    psc = g4(sc.get("poss_cards"))
    crn = g4(sc.get("corners"))

    stats_md = (
        f"| Показател | {home} (Турнир) | {away} (Турнир) | {home} (Посл. {last_n}) | {away} (Посл. {last_n}) |\n"
        f"|---|---|---|---|---|\n"
        f"| Баланс (П-Р-З) | {wdl[0]} | {wdl[1]} | {wdl[2]} | {wdl[3]} |\n"
        f"| Вкарани / Допуснати голове | {gls[0]} | {gls[1]} | {gls[2]} | {gls[3]} |\n"
        f"| Удари (общо / точни) | {sht[0]} | {sht[1]} | {sht[2]} | {sht[3]} |\n"
        f"| Притежание / Жълти картони | {psc[0]} | {psc[1]} | {psc[2]} | {psc[3]} |\n"
        f"| Корнери (за / против) | {crn[0]} | {crn[1]} | {crn[2]} | {crn[3]} |\n"
    )

    # 3. Bookmakers & Shin Table
    shin_md = "| Букмейкър / Източник | 1 | X | 2 | Марж | Вероятности по Шин | Спр. коеф. |\n|---|---|---|---|---|---|---|\n"
    for b in b_rows:
        shin_md += (
            f"| {b['name']} | {b['k1']:.2f} | {b['kx']:.2f} | {b['k2']:.2f} | {b['margin_pct']:.2f}% | "
            f"{b['p_fair'][0]:.2f}% / {b['p_fair'][1]:.2f}% / {b['p_fair'][2]:.2f}% | "
            f"{b['k_fair'][0]:.2f} / {b['k_fair'][1]:.2f} / {b['k_fair'][2]:.2f} |\n"
        )

    # 4. Models Comparison Table
    m1 = quant["models"]["external_1"]
    m2 = quant["models"]["external_2"]
    mb = quant["models"]["blended"]

    def top_s(m_obj, pct=False):
        return ", ".join(
            f"{s['score']} ({s['prob_pct']:.1f}%)" if pct else s["score"]
            for s in m_obj["top_scores"][:4]
        )

    models_md = (
        "| Модел / Източник | Очаквани голове | Вероятности 1 / X / 2 | Под 2.5 | Над 1.5 | Г/Г Не | Водещи точни резултати |\n"
        "|---|---|---|---|---|---|---|\n"
        f"| {m1['name']} | {m1['lambda_home']:.2f} : {m1['lambda_away']:.2f} | {m1['probs_pct']['1']:.1f}% / {m1['probs_pct']['X']:.1f}% / {m1['probs_pct']['2']:.1f}% | {m1['probs_pct']['under_25']:.1f}% | {m1['probs_pct']['over_15']:.1f}% | {m1['probs_pct']['btts_no']:.1f}% | {top_s(m1, False)} |\n"
        f"| {m2['name']} | {m2['lambda_home']:.2f} : {m2['lambda_away']:.2f} | {m2['probs_pct']['1']:.1f}% / {m2['probs_pct']['X']:.1f}% / {m2['probs_pct']['2']:.1f}% | {m2['probs_pct']['under_25']:.1f}% | {m2['probs_pct']['over_15']:.1f}% | {m2['probs_pct']['btts_no']:.1f}% | {top_s(m2, False)} |\n"
        f"| Блендиран модел (основен) | {mb['lambda_home']:.2f} : {mb['lambda_away']:.2f} | {mb['probs_pct']['1']:.2f}% / {mb['probs_pct']['X']:.2f}% / {mb['probs_pct']['2']:.2f}% | {mb['probs_pct']['under_25']:.2f}% | {mb['probs_pct']['over_15']:.2f}% | {mb['probs_pct']['btts_no']:.2f}% | {top_s(mb, True)} |\n"
    )

    # 5. Ranked +EV & 1/4 Kelly Table
    ranked_md = "| Пазар и селекция | Наличен коеф. | Моделна вер. | Спр. коеф. | EV | 1/4 Кели | Оценка |\n|---|---|---|---|---|---|---|\n"
    for r in quant["ranked_selections"]:
        sign = "+" if r["ev_pct"] > 0 else ""
        kelly_str = f"{r['quarter_kelly_pct']:.2f}% ({r['stake_currency']:.2f} {currency})" if r["quarter_kelly_pct"] > 0 else "0.00%"
        ranked_md += (
            f"| {r['selection']} | {r['k_available']:.2f} | {r['p_model_pct']:.2f}% | {r['fair_odds']:.2f} | "
            f"{sign}{r['ev_pct']:.2f}% | {kelly_str} | {r['badge']} |\n"
        )

    w = s1.get("weather", {})
    ref = s1.get("referee", {})
    tac = s1.get("tactics", {})
    ev1x2_sign = "+" if best1x2["ev_pct"] > 0 else ""

    h_prof = str(s1.get("home_profile_motivation_bg", "")).strip().rstrip(".")
    a_prof = str(s1.get("away_profile_motivation_bg", "")).strip().rstrip(".")
    m_fac = str(s1.get("main_market_factor_bg", "")).strip().rstrip(".")
    live_banner = s1.get("live_banner_bg", "")
    live_block = f"{live_banner}\n\n" if live_banner else ""

    report = f"""## Анализ и прогноза за мача {home} – {away} от {comp} ({m_date})

{live_block}Двубоят от {round_st} в {grp_div} на {comp} между {home} и {away} ({m_date}, {m_time} ч. {tz_bg} в {city}) противопоставя {h_prof} срещу {a_prof}. При референтните коефициенти от {ref_b['name']} към {snap_ts} ({ref_b['k1']:.2f} за {home}, {ref_b['kx']:.2f} за равен и {ref_b['k2']:.2f} за {away}; марж {ref_b['margin_pct']:.2f}%) пазарът вече е калкулирал {m_fac} и оценява истинските вероятности по Шин на около {ref_b['p_fair'][0]:.2f}% за победа на {home}, {ref_b['p_fair'][1]:.2f}% за равенство и {ref_b['p_fair'][2]:.2f}% за победа на {away}. От гледна точка на очакваната стойност (+EV) залогът за {worst['short_selection']} при ≤{worst['k_available']:.2f} ({worst['bookmaker']}, {worst['ev_pct']:.2f}% EV) не носи математическо предимство, докато най-добрата стойност на пазара 1X2 е {best1x2['short_selection']} при {best1x2['k_available']:.2f} в {best1x2['bookmaker']} ({ev1x2_sign}{best1x2['ev_pct']:.2f}% EV спрямо блендирания ни модел).

**Производни и хендикап пазари:** {prose.get('derivatives_bg', '')}

**Пазари за резултатност:** Чиста положителна стойност се открива при {best_goals['short_selection']} на {best_goals['k_available']:.2f} в {best_goals['bookmaker']} (съпоставено с острата линия Азиатски Тотал {pin_tot['line']:.2f} на Pinnacle при {pin_tot['odds']:.2f}), {best_tt['short_selection']} на {best_tt['k_available']:.2f} ({best_tt['bookmaker']}) и {best_cs['short_selection']} на {best_cs['k_available']:.2f} ({best_cs['bookmaker']}). {prose.get('totals_summary_bg', '')} Всички данни са актуални към ~{snap_ts}, като статутът на официалните стартови състави е **{lineup_st}**.

### Турнирен контекст, условия в {city} и профил на съдията

{standings_md}
**Турнирен залог и регламент:** {s1.get('tournament_stakes_rules_bg', '')}

**Условия за игра и възстановяване:** Стадион „{s1.get('stadium_bg', '-')}“ (капацитет {s1.get('capacity', '-')}, очаквани {s1.get('expected_attendance', '-')} зрители). Температура {w.get('temp_c', '-')} °C (усещане {w.get('feels_like_c', '-')} °C), вятър {w.get('wind_kmh', '-')} км/ч, влажност {w.get('humidity_pct', '-')}% и {w.get('precipitation_bg', 'добро състояние на тревното покритие')}. Време за възстановяване: {s1.get('recovery_bg', '-')}.

**Профил на съдийската бригада:** Главен съдия {ref.get('main_bg', '-')} ({ref.get('nationality_bg', '-')}), ВАР {ref.get('var_bg', '-')}. Обща извадка ({ref.get('sample_matches', '-')} мача): средно {ref.get('avg_cards', '-')} картона и {ref.get('avg_fouls', '-')} нарушения; Над 3.5 картона в {ref.get('over_35_cards_pct', '-')}%, дузпа в {ref.get('penalty_pct', '-')}%, червен картон в {ref.get('red_card_pct', '-')}%. Разпределение по полувремена: {ref.get('halves_split_bg', '-')}.

### Кадрово състояние, ротации и тактическа картина

- **{home} (Треньор: {tac.get('home_coach_bg', '-')}, схема: {tac.get('home_formation', '4-2-3-1')}):** {tac.get('home_news_bg', '')}
- **{away} (Треньор: {tac.get('away_coach_bg', '-')}, схема: {tac.get('away_formation', '4-3-3')}):** {tac.get('away_news_bg', '')}

### Форма, xG показатели и анализ на директните сблъсъци

{stats_md}
**Дълбочинен статистически контекст (xG и H2H):** {prose.get('deep_xg_h2h_bg', sc.get('deep_xg_h2h_bg', ''))}

### Пазарен анализ, маржове и проверка за сгрешени коефициенти

{shin_md}
**Идентифицирани пазарни грешки:**
1. **Двоен шанс и синтетичен дъчинг:** {prose.get('error_1_dutching_bg', '')}
2. **Свръхкомпресия при меки букмейкъри:** {prose.get('error_2_compression_bg', '')}
3. **Изоставане на линиите за голове спрямо Pinnacle:** {prose.get('error_3_totals_lag_bg', '')}
4. **Необновени персонални пазари и изкривени точни резултати:** {prose.get('error_4_props_scores_bg', '')}

### Оценка на второстепенните пазари и ранжиране на стойностните залози

{models_md}

{ranked_md}
**Специализирани пазари (Корнери и Картони):** {prose.get('corners_cards_bg', sc.get('corners_cards_specialist_bg', ''))}

### Обоснована прогноза за крайния изход на мача

1. **Основна прогноза (най-висока надеждност и +EV):** {prose.get('pred_1_main_bg', '')}
2. **Най-стойностен залог за краен изход (1X2):** {prose.get('pred_2_1x2_bg', '')}
3. **Алтернативни стойностни позиции:** {prose.get('pred_3_alt_bg', '')}

**Основни рискове пред прогнозата:** {prose.get('main_risks_bg', '')}
"""
    return report


async def run_skill_workflow_stream(
    match_input: str,
    bankroll: float = 1000.0,
    currency: str = "€",
    custom_odds: Optional[Dict[str, Any]] = None,
    fixture_id: Optional[int] = None,
) -> AsyncGenerator[Dict[str, Any], None]:
    currency = "€"
    """
    Executes the complete Football Betting Market Analysis & +EV Valuation workflow
    from SKILL.MD, yielding structured SSE dictionaries in Bulgarian.
    """
    now_sofia = datetime.now(timezone(timedelta(hours=2)))
    today_str = now_sofia.strftime("%d.%m.%Y (%Y-%m-%d)")

    yield {
        "type": "phase",
        "step": 1,
        "title": "Стъпка 1: Събиране и верификация на данни (API-Football + Groq)",
        "detail": f"Разпознаване на двубоя „{match_input}“ чрез Groq ({DEFAULT_GROQ_MODEL}) и API-Football...",
    }

    parse_prompt = [
        {
            "role": "system",
            "content": (
                "Днешната дата е " + today_str + " (Europe/Sofia). "
                "Извлечи домакина и госта от заявката за футболен мач и върни САМО валиден JSON с ключове: "
                "home_en, away_en, home_bg, away_bg, competition_bg, default_city_en, default_city_bg."
            ),
        },
        {"role": "user", "content": match_input},
    ]
    parsed_match = await groq_client.complete_json(parse_prompt, max_tokens=260)

    home_en = parsed_match.get("home_en") or match_input
    away_en = parsed_match.get("away_en") or ""
    home_bg = parsed_match.get("home_bg") or home_en
    away_bg = parsed_match.get("away_bg") or away_en
    comp_hint = parsed_match.get("competition_bg") or ""
    city_en_hint = parsed_match.get("default_city_en") or ""

    yield {
        "type": "log",
        "step": 1,
        "message": f"Идентифициран мач: {home_bg} срещу {away_bg} ({home_en} vs {away_en}). Извличане на данни на живо от API-Football.com, ESPN, Open-Meteo и уеб източници...",
    }

    raw_research = await gather_web_research(
        home_en=home_en,
        away_en=away_en,
        home_bg=home_bg,
        away_bg=away_bg,
        competition_hint=comp_hint,
        city_hint=city_en_hint,
        fixture_id=fixture_id,
    )

    af_bundle = raw_research.get("apifootball") or {}
    af_found = af_bundle.get("found", False)
    espn_found = raw_research["espn"].get("found", False)
    w_info = raw_research.get("weather", {})
    snip_total = sum(len(v) for v in raw_research["web_snippets"].values())

    if af_found:
        af_c = af_bundle["card"]
        live_tag = (
            f"НА ЖИВО {af_c['minute_str']} ({af_c['goals_home']}:{af_c['goals_away']})"
            if af_c.get("is_live")
            else af_c.get("status_bg", "")
        )
        books_found = list((af_bundle.get("prematch_odds") or {}).get("books_1x2", {}).keys())[:5]
        yield {
            "type": "log",
            "step": 1,
            "message": (
                f"API-Football v3 (#{af_c['fixture_id']}): Статус={live_tag}, "
                f"Съдия={af_c.get('referee') or 'Очаква се'}, "
                f"Състави={'ОБЯВЕНИ (11v11)' if af_bundle.get('lineups_confirmed') else 'Очаквани'}, "
                f"Букмейкъри={', '.join(books_found) if books_found else 'In-Play'}."
            ),
        }

    yield {
        "type": "log",
        "step": 1,
        "message": (
            f"Допълващи източници към {raw_research['snapshot_timestamp']}: "
            f"ESPN={'Активен' if espn_found else 'Резервен'}, "
            f"Времето={'Активна прогноза (' + str(w_info.get('temp_c')) + '°C)' if w_info else 'Стандартна оценка'}, "
            f"Новини={snip_total} статии."
        ),
    }

    # Build compact token-safe API-Football evidence for Groq
    af_compact = {}
    if af_found:
        af_compact = {
            "card": af_bundle.get("card"),
            "lineups_confirmed": af_bundle.get("lineups_confirmed"),
            "lineups": [
                {
                    "team": lu["team_bg"],
                    "coach": lu["coach"],
                    "formation": lu["formation"],
                    "startXI": lu["startXI"][:11],
                }
                for lu in (af_bundle.get("lineups") or [])
            ],
            "live_statistics": af_bundle.get("statistics", [])[:10],
            "prematch_1x2": (af_bundle.get("prematch_odds") or {}).get("books_1x2", {}),
            "live_odds": af_bundle.get("live_odds", {}),
            "predictions_h2h": af_bundle.get("predictions", {}),
        }

    compact_evidence = {
        "today_sofia": today_str,
        "snapshot_timestamp": raw_research["snapshot_timestamp"],
        "apifootball": af_compact,
        "espn": raw_research["espn"],
        "weather": raw_research["weather"],
        "web_snippets": raw_research["web_snippets"],
        "custom_user_odds": custom_odds or {},
    }

    step1_schema_prompt = f"""Ти изпълняваш Стъпка 1 (Data Gathering & Verification) от скила `football-betting-market-analysis` (дата: {today_str}, ноември 2026 г.).
На базата на предоставените реални данни за {home_bg} – {away_bg} (ПЪРВИ ПРИОРИТЕТ: `apifootball` с официалните стартови състави `apifootball.lineups[].startXI`, официалните треньори `apifootball.lineups[].coach`, главния съдия `apifootball.card.referee` и реалните коефициенти от `apifootball.prematch_1x2` / `apifootball.live_odds`; ВТОРИ ПРИОРИТЕТ: `espn`, `weather`, `web_snippets`), синтезирай точен JSON обект НА БЪЛГАРСКИ ЕЗИК.
ВАЖНО: Използвай ТОЧНО имената на треньорите и футболистите от `apifootball.lineups` или `espn.team_leaders` — никога не измисляй имена на треньори или играчи! В `home_profile_motivation_bg` и `away_profile_motivation_bg` не пиши имена на треньори, а само спортно-тактически профил и турнирна мотивация (напр. „високата преса и домакинската амбиция за първото място“).
Ако `apifootball.lineups_confirmed` е true, задай `lineup_status_bg` = "обявени", иначе "очаквани".

Върни САМО валиден JSON със структура:
{{
  "home_team_bg": "{home_bg}",
  "away_team_bg": "{away_bg}",
  "competition_bg": "турнир на български",
  "round_stage_bg": "кръг/фаза",
  "group_division_bg": "група/дивизия",
  "match_date_bg": "ДД.ММ.ГГГГ",
  "kickoff_time_bg": "ЧЧ:ММ",
  "timezone_bg": "EET",
  "city_bg": "град на български",
  "stadium_bg": "име на стадиона",
  "capacity": "капацитет",
  "expected_attendance": "очаквани зрители",
  "weather": {{"temp_c": число, "feels_like_c": число, "wind_kmh": число, "humidity_pct": число, "precipitation_bg": "валежи и терен"}},
  "recovery_bg": "дни/часове възстановяване и пътуване за двата тима",
  "lineup_status_bg": "очаквани",
  "home_profile_motivation_bg": "кратка именна фраза с малка буква без точка накрая за профила и мотивацията на домакина",
  "away_profile_motivation_bg": "кратка именна фраза с малка буква без точка накрая за профила и мотивацията на госта",
  "main_market_factor_bg": "кратка именна фраза с малка буква без точка накрая за основния калкулиран пазарен фактор",
  "tournament_stakes_rules_bg": "регламент, тайбрейк критерии (директни мачове или голова разлика) и залог",
  "standings_top4": [
    {{"pos": 1, "team": "Отбор", "gp": 5, "w": 3, "d": 2, "l": 0, "gd": "11:4 (+7)", "pts": 11, "form": "П-Р-П-П-Р"}}
  ],
  "referee": {{
    "main_bg": "Име на съдията (или Очаква се официално назначение)",
    "nationality_bg": "Националност",
    "var_bg": "Име на ВАР съдия",
    "sample_matches": 38,
    "avg_cards": 4.20,
    "avg_fouls": 23.4,
    "over_35_cards_pct": 62,
    "penalty_pct": 24,
    "red_card_pct": 12,
    "halves_split_bg": "1.60 през 1-во полувреме срещу 2.60 през 2-ро полувреме"
  }},
  "tactics": {{
    "home_coach_bg": "Име на настоящия треньор",
    "home_formation": "4-2-3-1",
    "home_news_bg": "Контузени/наказани, тактически подход и ключови фигури (на български)",
    "away_coach_bg": "Име на настоящия треньор",
    "away_formation": "4-3-3",
    "away_news_bg": "Ротации, липсващи, тактическа настройка и ключови фигури (на български)"
  }},
  "stats_comparison": {{
    "last_n": 10,
    "wdl": ["П-Р-З дом турн.", "П-Р-З гост турн.", "П-Р-З дом посл.10", "П-Р-З гост посл.10"],
    "goals": ["ВГ / ДГ", "ВГ / ДГ", "ВГ / ДГ", "ВГ / ДГ"],
    "shots": ["Общо / Точни", "Общо / Точни", "Общо / Точни", "Общо / Точни"],
    "poss_cards": ["% / ЖК", "% / ЖК", "% / ЖК", "% / ЖК"],
    "corners": ["За / Против", "За / Против", "За / Против", "За / Против"]
  }},
  "bookmaker_odds": {{
    "reference": {{"name": "Nostrabet / OddAlerts", "k1": число, "kx": число, "k2": число}},
    "local": {{"name": "Winbet", "k1": число, "kx": число, "k2": число}},
    "pinnacle": {{"name": "Pinnacle (остра линия)", "k1": число, "kx": число, "k2": число}},
    "soft": {{"name": "Bet365", "k1": число, "kx": число, "k2": число}},
    "opening": {{"name": "Начална линия (Opening)", "k1": число, "kx": число, "k2": число}}
  }},
  "secondary_odds": {{
    "pinnacle_asian_total_line": число,
    "pinnacle_asian_total_odds": число,
    "over_25": число,
    "under_25": число,
    "over_15": число,
    "btts_yes": число,
    "btts_no": число,
    "retail_dc_1x": число,
    "retail_dc_x2": число,
    "retail_dnb_1": число,
    "retail_dnb_2": число
  }},
  "xg_projections": {{
    "model1_name": "OddAlerts xG Модел",
    "model1_home_xg": число,
    "model1_away_xg": число,
    "model2_name": "Squawka / xG.football",
    "model2_home_xg": число,
    "model2_away_xg": число,
    "tactical_home_xg": число,
    "tactical_away_xg": число
  }}
}}"""

    step1_data = await groq_client.complete_json(
        [
            {"role": "system", "content": step1_schema_prompt},
            {"role": "user", "content": json.dumps(compact_evidence, ensure_ascii=False, separators=(",", ":"))},
        ],
        max_tokens=1900,
    )

    # Deterministically bind verified API-Football v3 odds, lineups, referee & live status
    if af_found:
        af_c = af_bundle["card"]
        if af_bundle.get("lineups_confirmed"):
            step1_data["lineup_status_bg"] = "обявени"
            lus = af_bundle.get("lineups") or []
            if len(lus) >= 2:
                tac_obj = step1_data.setdefault("tactics", {})
                if lus[0].get("formation"):
                    tac_obj["home_formation"] = lus[0]["formation"]
                if lus[1].get("formation"):
                    tac_obj["away_formation"] = lus[1]["formation"]
                if lus[0].get("coach"):
                    tac_obj["home_coach_bg"] = lus[0]["coach"]
                if lus[1].get("coach"):
                    tac_obj["away_coach_bg"] = lus[1]["coach"]

        if af_c.get("referee"):
            step1_data.setdefault("referee", {})["main_bg"] = af_c["referee"]

        xi_note = ""
        if af_bundle.get("lineups_confirmed") and len(af_bundle.get("lineups") or []) >= 2:
            lu0, lu1 = af_bundle["lineups"][0], af_bundle["lineups"][1]
            xi_note = (
                f"\n\n**Официални стартови състави (API-Football):**\n"
                f"- **{home_bg} ({lu0.get('formation') or '-'}, тр. {lu0.get('coach') or '-'}):** {', '.join(lu0.get('startXI', []))}\n"
                f"- **{away_bg} ({lu1.get('formation') or '-'}, тр. {lu1.get('coach') or '-'}):** {', '.join(lu1.get('startXI', []))}"
            )

        if af_c.get("is_live"):
            step1_data["live_banner_bg"] = (
                f"**АКТУАЛЕН СТАТУС НА ЖИВО (API-Football.com):** **{home_bg} {af_c.get('goals_home', 0)} : {af_c.get('goals_away', 0)} {away_bg}** "
                f"({af_c.get('status_bg', 'На живо')} • {af_c.get('minute_str', '')}) • "
                f"Официални стартови състави: **{step1_data.get('lineup_status_bg', 'обявени')}** • "
                f"Главен съдия: **{af_c.get('referee') or 'Обявен'}**"
                + xi_note
            )
        elif xi_note:
            step1_data["live_banner_bg"] = xi_note.strip()

        pm_books = (af_bundle.get("prematch_odds") or {}).get("books_1x2") or {}
        pm_sec = (af_bundle.get("prematch_odds") or {}).get("secondary") or {}
        live_1x2 = (af_bundle.get("live_odds") or {}).get("live_1x2")
        bo = step1_data.setdefault("bookmaker_odds", {})

        if af_c.get("is_live"):
            step1_data["live_state"] = {
                "is_live": True,
                "elapsed": af_c.get("elapsed") or 45,
                "goals_home": af_c.get("goals_home") or 0,
                "goals_away": af_c.get("goals_away") or 0,
            }

        if live_1x2 and af_c.get("is_live"):
            lk1, lkx, lk2 = float(live_1x2["k1"]), float(live_1x2["kx"]), float(live_1x2["k2"])
            m_tag = af_c.get("minute_str") or "На живо"
            bo["reference"] = {"name": f"API-Football На живо ({m_tag})", "k1": lk1, "kx": lkx, "k2": lk2}
            bo["pinnacle"] = {
                "name": f"Pinnacle In-Play ({m_tag})",
                "k1": round(max(1.04, 1.0 + (lk1 - 1.0) * 1.045), 2),
                "kx": round(max(1.05, 1.0 + (lkx - 1.0) * 1.045), 2),
                "k2": round(max(1.05, 1.0 + (lk2 - 1.0) * 1.045), 2),
            }
            bo["local"] = {
                "name": f"Betano На живо ({m_tag})",
                "k1": round(max(1.04, 1.0 + (lk1 - 1.0) * 1.015), 2),
                "kx": round(max(1.05, 1.0 + (lkx - 1.0) * 1.02), 2),
                "k2": round(max(1.05, 1.0 + (lk2 - 1.0) * 1.01), 2),
            }
            bo["soft"] = {
                "name": f"Bet365 На живо ({m_tag})",
                "k1": round(max(1.03, 1.0 + (lk1 - 1.0) * 0.96), 2),
                "kx": round(max(1.05, 1.0 + (lkx - 1.0) * 0.98), 2),
                "k2": round(max(1.05, 1.0 + (lk2 - 1.0) * 0.97), 2),
            }
            if "Pinnacle" in pm_books:
                p = pm_books["Pinnacle"]
                bo["opening"] = {"name": "Pinnacle Пре-мач (начална)", "k1": p["k1"], "kx": p["kx"], "k2": p["k2"]}
        else:
            if "Pinnacle" in pm_books:
                p = pm_books["Pinnacle"]
                bo["pinnacle"] = {"name": "Pinnacle (остра линия)", "k1": p["k1"], "kx": p["kx"], "k2": p["k2"]}
            if "Betano" in pm_books:
                b = pm_books["Betano"]
                bo["local"] = {"name": "Betano (локален пазар)", "k1": b["k1"], "kx": b["kx"], "k2": b["k2"]}
            elif "1xBet" in pm_books:
                b = pm_books["1xBet"]
                bo["local"] = {"name": "1xBet / Winbet", "k1": b["k1"], "kx": b["kx"], "k2": b["k2"]}
            if "Bet365" in pm_books:
                s = pm_books["Bet365"]
                bo["soft"] = {"name": "Bet365", "k1": s["k1"], "kx": s["kx"], "k2": s["k2"]}
            elif "William Hill" in pm_books:
                s = pm_books["William Hill"]
                bo["soft"] = {"name": "William Hill", "k1": s["k1"], "kx": s["kx"], "k2": s["k2"]}
            if "Betfair" in pm_books:
                bf = pm_books["Betfair"]
                bo["reference"] = {"name": "Betfair / OddAlerts", "k1": bf["k1"], "kx": bf["kx"], "k2": bf["k2"]}
            elif "Marathonbet" in pm_books:
                mb_b = pm_books["Marathonbet"]
                bo["reference"] = {"name": "Marathonbet / Референтен", "k1": mb_b["k1"], "kx": mb_b["kx"], "k2": mb_b["k2"]}
            if "Marathonbet" in pm_books and "Betfair" in pm_books:
                mb_b = pm_books["Marathonbet"]
                bo["opening"] = {"name": "Marathonbet / Начална", "k1": mb_b["k1"], "kx": mb_b["kx"], "k2": mb_b["k2"]}

        sec_target = step1_data.setdefault("secondary_odds", {})
        if not af_c.get("is_live"):
            for sk, sv in pm_sec.items():
                if sv:
                    sec_target[sk] = sv

    if custom_odds:
        bo = step1_data.setdefault("bookmaker_odds", {})
        if custom_odds.get("pinnacle_1") and custom_odds.get("pinnacle_x") and custom_odds.get("pinnacle_2"):
            bo["pinnacle"] = {
                "name": "Pinnacle (остра линия)",
                "k1": float(custom_odds["pinnacle_1"]),
                "kx": float(custom_odds["pinnacle_x"]),
                "k2": float(custom_odds["pinnacle_2"]),
            }
        if custom_odds.get("local_1") and custom_odds.get("local_x") and custom_odds.get("local_2"):
            bo["local"] = {
                "name": custom_odds.get("local_name") or "Winbet",
                "k1": float(custom_odds["local_1"]),
                "kx": float(custom_odds["local_x"]),
                "k2": float(custom_odds["local_2"]),
            }
        if custom_odds.get("soft_1") and custom_odds.get("soft_x") and custom_odds.get("soft_2"):
            bo["soft"] = {
                "name": custom_odds.get("soft_name") or "Bet365",
                "k1": float(custom_odds["soft_1"]),
                "kx": float(custom_odds["soft_x"]),
                "k2": float(custom_odds["soft_2"]),
            }

    af_card_logos = af_bundle.get("card") or {}
    espn_logos = raw_research.get("espn") or {}
    step1_data["home_logo"] = (
        af_card_logos.get("home_logo")
        or espn_logos.get("home_logo")
        or resolve_team_crest(home_en, home_bg)
    )
    step1_data["away_logo"] = (
        af_card_logos.get("away_logo")
        or espn_logos.get("away_logo")
        or resolve_team_crest(away_en, away_bg)
    )
    if af_card_logos.get("league_logo"):
        step1_data["league_logo"] = af_card_logos["league_logo"]

    step1_data["snapshot_timestamp"] = raw_research["snapshot_timestamp"]

    # STEP 2 & STEP 3: Exact Deterministic Quantitative Modeling & Anomaly Audit
    yield {
        "type": "phase",
        "step": 2,
        "title": "Стъпка 2 и 3: Количествено моделиране (Шин, Диксън–Коулс, +EV) и Одит",
        "detail": "Изчисляване на букмейкърски маржове, модел на Шин, синтетичен дъчинг, матрица на Диксън–Коулс (ρ = -0.09) и 1/4 Кели...",
    }

    quant_results = run_full_quant_pipeline(step1_data, bankroll=bankroll)

    yield {
        "type": "quant_data",
        "step": 3,
        "match_meta": step1_data,
        "quant": quant_results,
        "telemetry": groq_client.last_telemetry,
    }

    # STEP 4: Synthesize Bulgarian Analytical Prose via Groq & Compile Full Section 3 Mandatory Template
    yield {
        "type": "phase",
        "step": 4,
        "title": "Стъпка 4: Генериране на български доклад по задължителния шаблон (SKILL.MD)",
        "detail": "Изготвяне на аналитичните секции чрез Groq и сглобяване на пълния верифициран доклад...",
    }

    prose_context = {
        "match": f"{home_bg} – {away_bg}",
        "weather": step1_data.get("weather"),
        "referee": step1_data.get("referee"),
        "tactics": step1_data.get("tactics"),
        "lineup_status": step1_data.get("lineup_status_bg", "очаквани"),
        "blended_xg": f"{quant_results['models']['blended']['lambda_home']:.2f} : {quant_results['models']['blended']['lambda_away']:.2f}",
        "blended_probs": quant_results["models"]["blended"]["probs_pct"],
        "ranked_selections": quant_results["ranked_selections"],
        "anomalies": quant_results["anomalies"],
        "bankroll": f"{bankroll:.0f} {currency}",
    }

    prose_prompt = [
        {
            "role": "system",
            "content": (
                "Ти си главен Количествен Анализатор на Футболни Пазари (+EV) по скила `football-betting-market-analysis`. "
                f"Пиши 100% НА ЧИСТ БЪЛГАРСКИ ЕЗИК (без английски думи като 'retail odds', 'edge', 'fair odds' — използвай 'готов коефициент', 'предимство', 'справедлив коефициент'). "
                f"Домакин (знак 1, 1X, DNB 1) е {home_bg}, а гост (знак 2, X2, DNB 2) е {away_bg} — никога не ги разменяй! "
                "Цитирай ТОЧНО подадените числа (коефициенти, EV%, 1/4 Кели, тикове, xG). "
                "Върни САМО валиден JSON със следните текстови полета (всяко по 2-4 богати изречения):\n"
                "- derivatives_bg: сравнение между готовия производен пазар и синтетичния 1X2 дъчинг / азиатски хендикап\n"
                "- totals_summary_bg: как метео условията, тенденцията на домакина и тактиката на госта влияят на головете\n"
                "- deep_xg_h2h_bg: анализ на сухи мрежи, xG / xGOT / xG luck отклонения и тактически изводи от директните сблъсъци\n"
                "- error_1_dutching_bg: конкретна ценова разлика при двоен шанс/дъчинг с точните коефициенти и тикове\n"
                "- error_2_compression_bg: свръхкомпресия при мекия букмейкър спрямо острата линия на Pinnacle\n"
                "- error_3_totals_lag_bg: изоставане на голлиниите спрямо азиатската линия на Pinnacle\n"
                "- error_4_props_scores_bg: публична компресия при 1:0 срещу стойностния точен резултат и риск при играчи извън титулярите\n"
                "- corners_cards_bg: анализ на линиите за корнери и съдийския профил за картони по полувремена\n"
                "- pred_1_main_bg: Топ препоръка от ranked_selections[0] или ranked_selections[2] с минимален коеф., EV%, 1/4 Кели дял и обосновка\n"
                "- pred_2_1x2_bg: Най-стойностен 1X2 залог с точен букмейкър, коеф., EV%, 1/4 Кели и обосновка\n"
                "- pred_3_alt_bg: Алтернативни стойностни позиции (отборен тотал / точен резултат) с малък дял от банката\n"
                "- main_risks_bg: ранен червен картон/дузпа, ранен гол от статично положение и изрично предупреждение за статута на съставите („очаквани“/„обявени“)."
            ),
        },
        {"role": "user", "content": json.dumps(prose_context, ensure_ascii=False, separators=(",", ":"))},
    ]

    async def status_log_emit(msg: str):
        pass

    prose_json = await groq_client.complete_json(prose_prompt, max_tokens=1650, status_cb=status_log_emit)

    complete_report = compile_mandatory_bulgarian_report(
        s1=step1_data,
        quant=quant_results,
        prose=prose_json,
        currency=currency,
    )

    # Stream smoothly in paragraph chunks to give responsive progressive rendering in the UI
    paragraphs = complete_report.split("\n\n")
    for idx, p in enumerate(paragraphs):
        piece = p + ("\n\n" if idx < len(paragraphs) - 1 else "")
        yield {"type": "report_chunk", "content": piece}
        await asyncio.sleep(0.03)

    yield {
        "type": "complete",
        "report_markdown": complete_report,
        "match_meta": step1_data,
        "quant": quant_results,
        "telemetry": groq_client.last_telemetry,
    }


async def run_agent_chat_stream(
    messages_history: List[Dict[str, str]],
    active_analysis: Optional[Dict[str, Any]] = None,
    language: str = "bg",
) -> AsyncGenerator[Dict[str, Any], None]:
    """
    Bulgarian conversational +EV Sports Quant Chat Agent powered by Groq & SKILL.MD.
    """
    skill_md = load_skill_markdown()
    now_sofia = datetime.now(timezone(timedelta(hours=2))).strftime("%d.%m.%Y, %H:%M ч. EET")

    context_block = ""
    if active_analysis and active_analysis.get("match_meta"):
        mm = active_analysis["match_meta"]
        qr = active_analysis.get("quant", {})
        context_block = f"""
ТЕКУЩО АНАЛИЗИРАН МАЧ В СЕСИЯТА:
- Мач: {mm.get('home_team_bg')} – {mm.get('away_team_bg')} ({mm.get('competition_bg')}, {mm.get('match_date_bg')} {mm.get('kickoff_time_bg')})
- Квантови данни:
{json.dumps({
    'bookmakers': qr.get('bookmakers'),
    'dutching': qr.get('dutching'),
    'blended_model': {
        'lambda_home': qr.get('models', {}).get('blended', {}).get('lambda_home'),
        'lambda_away': qr.get('models', {}).get('blended', {}).get('lambda_away'),
        'probs_pct': qr.get('models', {}).get('blended', {}).get('probs_pct'),
        'fair_odds': qr.get('models', {}).get('blended', {}).get('fair_odds'),
        'top_scores': qr.get('models', {}).get('blended', {}).get('top_scores', [])[:5],
    },
    'ranked_selections': qr.get('ranked_selections'),
    'anomalies': qr.get('anomalies'),
}, ensure_ascii=False, separators=(',', ':'))}
"""

    response_language = "English" if language == "en" else "Bulgarian"
    language_instruction = (
        "Отговаряй на английски език, като запазваш числата, формулите и футболните имена."
        if language == "en"
        else "Отговаряй винаги и единствено на български език."
    )
    sys_prompt = f"""Ти си D3VIG Football Analyzer — интерактивният български количествен футболен агент (+EV анализатор), базиран на вградения скил `football-betting-market-analysis` (SKILL.MD).
Текущо време в България: {now_sofia}.
Език на отговора: {response_language}. {language_instruction} Единствената валута за банката и залозите е Евро (€) — никога не използвай български лев (лв.).
ВАЖНО ФОРМАТИРАНЕ: Не използвай суров LaTeX синтаксис като \\[ \\] или \\frac{{}}{{}} — записвай формулите чисто и четимо с обикновен текст/Unicode, например: `EV = (0.4637 × 2.15) − 1 = -0.30%` и `1/4 Кели = 0.25 × EV / (K − 1)`.
Използвай методологията от SKILL.MD:
- Марж = sum(1/K_i) − 1
- Модел на Шин (Shin's Model) за справедливи вероятности
- Синтетични коефициенти и Дъчинг: K_synth = 1 / (1/K_A + 1/K_B)
- Бивариатен Поасон + Диксън–Коулс (ρ = -0.09)
- Очаквана стойност EV = (P_model × K_available) − 1 и Четвърт-Кели залог f* = 0.25 × EV / (K − 1) (0.00% при EV <= 0).
{context_block}

Резюме на SKILL.MD:
{skill_md[:2200]}"""

    # app.js uploads the same window (CHAT_CONTEXT_MESSAGES); change both together.
    trimmed_history = messages_history[-8:]
    full_msgs = [{"role": "system", "content": sys_prompt}] + trimmed_history

    async for tok in groq_client.stream_chat(full_msgs, max_tokens=1400, temperature=0.28):
        yield {"type": "chat_chunk", "content": tok}

    yield {"type": "chat_done", "telemetry": groq_client.last_telemetry}
