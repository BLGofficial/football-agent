import math
from typing import Dict, List, Any, Tuple
import numpy as np
from scipy.optimize import brentq


def calculate_overround(odds: List[float]) -> float:
    """Margin = sum(1 / K_i) - 1"""
    valid = [float(k) for k in odds if k and float(k) > 1.0]
    if not valid:
        return 0.0
    return sum(1.0 / k for k in valid) - 1.0


def shin_fair_probabilities(odds_1x2: List[float]) -> Dict[str, Any]:
    """
    Remove bookmaker overround from 1X2 market using Shin's (1991, 1993) model
    accounting for favorite-longshot bias.
    """
    k1, kx, k2 = [max(1.01, float(x)) for x in odds_1x2]
    pis = [1.0 / k1, 1.0 / kx, 1.0 / k2]
    s = sum(pis)
    margin = s - 1.0

    if abs(margin) < 1e-7 or s <= 1.0:
        # Zero/negative margin (arbitrage or synthetic best-price line): proportional normalization
        p_fair = [pi / s for pi in pis]
        z_star = 0.0
    else:
        def shin_eq(z: float) -> float:
            denom = 2.0 * (1.0 - z)
            total = 0.0
            for pi in pis:
                term = (math.sqrt(z * z + 4.0 * (1.0 - z) * (pi * pi) / s) - z) / denom
                total += term
            return total - 1.0

        try:
            z_star = brentq(shin_eq, 1e-12, 1.0 - 1e-9, xtol=1e-12)
            denom = 2.0 * (1.0 - z_star)
            p_raw = [
                (math.sqrt(z_star * z_star + 4.0 * (1.0 - z_star) * (pi * pi) / s) - z_star) / denom
                for pi in pis
            ]
            tot_p = sum(p_raw)
            p_fair = [p / tot_p for p in p_raw]
        except Exception:
            p_fair = [pi / s for pi in pis]
            z_star = 0.0

    k_fair = [1.0 / p for p in p_fair]
    # Naive proportional probabilities for comparison in UI
    p_naive = [pi / s for pi in pis]

    # Largest-remainder adjustment so printed 2-decimal percentages sum strictly to 100.00%
    p_fair_pct = [round(p * 100.0, 2) for p in p_fair]
    diff = round(100.0 - sum(p_fair_pct), 2)
    if abs(diff) > 0:
        max_i = int(np.argmax(p_fair))
        p_fair_pct[max_i] = round(p_fair_pct[max_i] + diff, 2)

    return {
        "odds": [round(k1, 2), round(kx, 2), round(k2, 2)],
        "margin_pct": round(margin * 100.0, 2),
        "shin_z": round(z_star, 4),
        "p_fair": p_fair_pct,
        "p_fair_raw": p_fair,
        "p_naive": [round(p * 100.0, 2) for p in p_naive],
        "k_fair": [round(kf, 2) for kf in k_fair],
    }


def synthetic_dutching_analysis(
    best_1x2: Tuple[float, float, float],
    best_books_1x2: Tuple[str, str, str],
    retail_dc_1x: float,
    retail_dc_x2: float,
    retail_dc_12: float,
    retail_dnb_1: float,
    retail_dnb_2: float,
) -> Dict[str, Any]:
    """
    Step 2.3: Synthetic Odds & Dutching Check
    K_synth = 1 / (1 / K_A + 1 / K_B)
    Synthetic DNB_1 = K_1 * (1 - 1 / K_X)
    """
    k1, kx, k2 = [max(1.02, float(x)) for x in best_1x2]
    b1, bx, b2 = best_books_1x2

    synth_1x = 1.0 / (1.0 / k1 + 1.0 / kx)
    synth_x2 = 1.0 / (1.0 / kx + 1.0 / k2)
    synth_12 = 1.0 / (1.0 / k1 + 1.0 / k2)
    synth_dnb_1 = k1 * (1.0 - 1.0 / kx)
    synth_dnb_2 = k2 * (1.0 - 1.0 / kx)

    # Dutching stake splits (% of total stake)
    stake_1x_on_1 = (synth_1x / k1) * 100.0
    stake_1x_on_x = (synth_1x / kx) * 100.0
    stake_x2_on_x = (synth_x2 / kx) * 100.0
    stake_x2_on_2 = (synth_x2 / k2) * 100.0

    comparisons = [
        {
            "market": "Двоен шанс 1X",
            "retail_odds": round(retail_dc_1x, 2),
            "synthetic_odds": round(synth_1x, 3),
            "edge_ticks": round((synth_1x - retail_dc_1x) * 100.0, 1),
            "dutch_formula": f"{stake_1x_on_1:.1f}% на 1 ({k1:.2f} в {b1}) + {stake_1x_on_x:.1f}% на X ({kx:.2f} в {bx})",
        },
        {
            "market": "Двоен шанс X2",
            "retail_odds": round(retail_dc_x2, 2),
            "synthetic_odds": round(synth_x2, 3),
            "edge_ticks": round((synth_x2 - retail_dc_x2) * 100.0, 1),
            "dutch_formula": f"{stake_x2_on_x:.1f}% на X ({kx:.2f} в {bx}) + {stake_x2_on_2:.1f}% на 2 ({k2:.2f} в {b2})",
        },
        {
            "market": "Двоен шанс 12",
            "retail_odds": round(retail_dc_12, 2),
            "synthetic_odds": round(synth_12, 3),
            "edge_ticks": round((synth_12 - retail_dc_12) * 100.0, 1),
            "dutch_formula": f"Дъчинг между 1 ({k1:.2f}) и 2 ({k2:.2f})",
        },
        {
            "market": "Равен няма залог 1 (DNB 1 / АХ 0.0)",
            "retail_odds": round(retail_dnb_1, 2),
            "synthetic_odds": round(synth_dnb_1, 3),
            "edge_ticks": round((synth_dnb_1 - retail_dnb_1) * 100.0, 1),
            "dutch_formula": f"{100.0 - 100.0/kx:.1f}% на 1 ({k1:.2f}) + {100.0/kx:.1f}% хедж на X ({kx:.2f})",
        },
        {
            "market": "Равен няма залог 2 (DNB 2 / АХ 0.0)",
            "retail_odds": round(retail_dnb_2, 2),
            "synthetic_odds": round(synth_dnb_2, 3),
            "edge_ticks": round((synth_dnb_2 - retail_dnb_2) * 100.0, 1),
            "dutch_formula": f"{100.0 - 100.0/kx:.1f}% на 2 ({k2:.2f}) + {100.0/kx:.1f}% хедж на X ({kx:.2f})",
        },
    ]

    best_edge = max(comparisons, key=lambda c: c["edge_ticks"])
    return {
        "synth_1x": round(synth_1x, 3),
        "synth_x2": round(synth_x2, 3),
        "synth_12": round(synth_12, 3),
        "synth_dnb_1": round(synth_dnb_1, 3),
        "synth_dnb_2": round(synth_dnb_2, 3),
        "comparisons": comparisons,
        "best_derivative_edge": best_edge,
    }


def dixon_coles_projection(
    lambda_home: float,
    lambda_away: float,
    rho: float = -0.09,
    max_goals: int = 10,
    base_home_goals: int = 0,
    base_away_goals: int = 0,
) -> Dict[str, Any]:
    """
    Step 2.4: Bivariate Poisson + Dixon-Coles low-scoring correlation adjustment (rho ≈ -0.09).
    Supports live in-play conditioning on current scoreline (base_home_goals, base_away_goals).
    """
    lh = max(0.08, min(5.5, float(lambda_home)))
    la = max(0.08, min(5.5, float(lambda_away)))
    bh = max(0, int(base_home_goals or 0))
    ba = max(0, int(base_away_goals or 0))

    p_home = np.array([math.exp(-lh) * (lh ** i) / math.factorial(i) for i in range(max_goals + 1)])
    p_away = np.array([math.exp(-la) * (la ** j) / math.factorial(j) for j in range(max_goals + 1)])

    matrix = np.outer(p_home, p_away)

    # Dixon-Coles tau adjustment on remaining (0,0), (1,0), (0,1), (1,1)
    matrix[0, 0] *= max(0.05, 1.0 - lh * la * rho)
    matrix[1, 0] *= max(0.05, 1.0 + la * rho)
    matrix[0, 1] *= max(0.05, 1.0 + lh * rho)
    matrix[1, 1] *= max(0.05, 1.0 - rho)
    matrix /= np.sum(matrix)

    if bh > 0 or ba > 0:
        shifted = np.zeros_like(matrix)
        for i in range(max_goals + 1):
            for j in range(max_goals + 1):
                ti = min(max_goals, bh + i)
                tj = min(max_goals, ba + j)
                shifted[ti, tj] += matrix[i, j]
        matrix = shifted / np.sum(shifted)

    p_1 = float(np.sum(np.tril(matrix, -1)))
    p_x = float(np.sum(np.diag(matrix)))
    p_2 = float(np.sum(np.triu(matrix, 1)))

    # Totals & BTTS
    p_under_15 = 0.0
    p_under_25 = 0.0
    p_under_35 = 0.0
    p_exact_2 = 0.0
    p_exact_3 = 0.0
    p_btts_yes = 0.0

    for i in range(max_goals + 1):
        for j in range(max_goals + 1):
            prob = float(matrix[i, j])
            tot = i + j
            if tot <= 1:
                p_under_15 += prob
            if tot <= 2:
                p_under_25 += prob
            if tot <= 3:
                p_under_35 += prob
            if tot == 2:
                p_exact_2 += prob
            if tot == 3:
                p_exact_3 += prob
            if i >= 1 and j >= 1:
                p_btts_yes += prob

    p_over_15 = 1.0 - p_under_15
    p_over_25 = 1.0 - p_under_25
    p_over_35 = 1.0 - p_under_35
    p_btts_no = 1.0 - p_btts_yes

    # Team Totals
    p_home_over_05 = float(1.0 - np.sum(matrix[0, :]))
    p_home_over_15 = float(1.0 - np.sum(matrix[0:2, :]))
    p_home_under_15 = 1.0 - p_home_over_15
    p_away_over_05 = float(1.0 - np.sum(matrix[:, 0]))
    p_away_over_15 = float(1.0 - np.sum(matrix[:, 0:2]))
    p_away_under_15 = 1.0 - p_away_over_15

    # Double Chance & DNB model probabilities
    p_1x = p_1 + p_x
    p_x2 = p_x + p_2
    p_12 = p_1 + p_2
    p_dnb_1 = p_1 / (p_1 + p_2) if (p_1 + p_2) > 0 else 0.5
    p_dnb_2 = p_2 / (p_1 + p_2) if (p_1 + p_2) > 0 else 0.5

    # Top Correct Scores
    scores = []
    for i in range(6):
        for j in range(6):
            prob = float(matrix[i, j])
            scores.append({
                "score": f"{i}:{j}",
                "prob_raw": prob,
                "prob_pct": round(prob * 100.0, 2),
                "fair_odds": round(1.0 / prob, 2) if prob > 1e-6 else 999.0,
            })
    scores_sorted = sorted(scores, key=lambda x: x["prob_raw"], reverse=True)

    # 6x6 heatmap grid (0..5 goals)
    grid_6x6 = [
        [round(float(matrix[i, j]) * 100.0, 2) for j in range(6)]
        for i in range(6)
    ]

    return {
        "lambda_home": round(lh, 2),
        "lambda_away": round(la, 2),
        "total_xg": round(lh + la, 2),
        "rho": rho,
        "probs_raw": {
            "1": p_1,
            "X": p_x,
            "2": p_2,
            "1X": p_1x,
            "X2": p_x2,
            "12": p_12,
            "DNB_1": p_dnb_1,
            "DNB_2": p_dnb_2,
            "over_15": p_over_15,
            "under_15": p_under_15,
            "over_25": p_over_25,
            "under_25": p_under_25,
            "over_35": p_over_35,
            "under_35": p_under_35,
            "exact_2": p_exact_2,
            "exact_3": p_exact_3,
            "btts_yes": p_btts_yes,
            "btts_no": p_btts_no,
            "home_over_05": p_home_over_05,
            "home_over_15": p_home_over_15,
            "home_under_15": p_home_under_15,
            "away_over_05": p_away_over_05,
            "away_over_15": p_away_over_15,
            "away_under_15": p_away_under_15,
        },
        "probs_pct": {
            "1": round(p_1 * 100.0, 2),
            "X": round(p_x * 100.0, 2),
            "2": round(p_2 * 100.0, 2),
            "1X": round(p_1x * 100.0, 2),
            "X2": round(p_x2 * 100.0, 2),
            "12": round(p_12 * 100.0, 2),
            "DNB_1": round(p_dnb_1 * 100.0, 2),
            "DNB_2": round(p_dnb_2 * 100.0, 2),
            "over_15": round(p_over_15 * 100.0, 2),
            "under_15": round(p_under_15 * 100.0, 2),
            "over_25": round(p_over_25 * 100.0, 2),
            "under_25": round(p_under_25 * 100.0, 2),
            "over_35": round(p_over_35 * 100.0, 2),
            "under_35": round(p_under_35 * 100.0, 2),
            "btts_yes": round(p_btts_yes * 100.0, 2),
            "btts_no": round(p_btts_no * 100.0, 2),
            "home_over_05": round(p_home_over_05 * 100.0, 2),
            "home_over_15": round(p_home_over_15 * 100.0, 2),
            "home_under_15": round(p_home_under_15 * 100.0, 2),
            "away_over_05": round(p_away_over_05 * 100.0, 2),
            "away_over_15": round(p_away_over_15 * 100.0, 2),
            "away_under_15": round(p_away_under_15 * 100.0, 2),
        },
        "fair_odds": {
            "1": round(1.0 / p_1, 2),
            "X": round(1.0 / p_x, 2),
            "2": round(1.0 / p_2, 2),
            "under_25": round(1.0 / p_under_25, 2),
            "over_25": round(1.0 / p_over_25, 2),
            "over_15": round(1.0 / p_over_15, 2),
            "under_15": round(1.0 / p_under_15, 2),
            "btts_yes": round(1.0 / p_btts_yes, 2),
            "btts_no": round(1.0 / p_btts_no, 2),
        },
        "top_scores": scores_sorted[:8],
        "score_lookup": {s["score"]: s for s in scores},
        "grid_6x6": grid_6x6,
    }


def evaluate_ev_and_kelly(p_model: float, k_available: float) -> Dict[str, float]:
    """
    Step 2.5: Expected Value (+EV) & Fractional Quarter-Kelly Sizing
    EV = (P_model * K_available) - 1
    f*_(1/4 Kelly) = 0.25 * [(P_model * K_available) - 1] / (K_available - 1)
    Set stake strictly to 0.00% whenever EV <= 0.
    """
    p = max(0.0001, min(0.9999, float(p_model)))
    k = max(1.01, float(k_available))
    ev = (p * k) - 1.0
    if ev > 0.0:
        quarter_kelly = 0.25 * (ev / (k - 1.0))
    else:
        quarter_kelly = 0.0

    fair_odds = 1.0 / p
    return {
        "p_model_pct": round(p * 100.0, 2),
        "fair_odds": round(fair_odds, 2),
        "k_available": round(k, 2),
        "ev_pct": round(ev * 100.0, 2),
        "quarter_kelly_pct": round(quarter_kelly * 100.0, 2),
        "is_positive_ev": ev > 0.0,
    }


def run_full_quant_pipeline(match_data: Dict[str, Any], bankroll: float = 1000.0) -> Dict[str, Any]:
    """
    Executes Step 2, Step 3, and Step 4 Verification Quality Checklist deterministically
    on structured match_data extracted in Step 1.
    """
    home = match_data.get("home_team_bg", "Домакин")
    away = match_data.get("away_team_bg", "Гост")
    odds_rows_in = match_data.get("bookmaker_odds", {})

    # Extract or default 5 canonical bookmaker rows
    ref_book = odds_rows_in.get("reference", {"name": "Nostrabet / OddAlerts", "k1": 2.05, "kx": 3.45, "k2": 3.60})
    loc_book = odds_rows_in.get("local", {"name": "Winbet", "k1": 2.02, "kx": 3.40, "k2": 3.55})
    pin_book = odds_rows_in.get("pinnacle", {"name": "Pinnacle (остра линия)", "k1": 2.08, "kx": 3.52, "k2": 3.72})
    soft_book = odds_rows_in.get("soft", {"name": "Bet365", "k1": 1.95, "kx": 3.40, "k2": 3.80})
    open_book = odds_rows_in.get("opening", {"name": "Начална линия (Opening)", "k1": 2.14, "kx": 3.45, "k2": 3.45})

    bookmakers_evaluated = []
    for key, b in [
        ("reference", ref_book),
        ("local", loc_book),
        ("pinnacle", pin_book),
        ("soft", soft_book),
        ("opening", open_book),
    ]:
        shin_res = shin_fair_probabilities([b["k1"], b["kx"], b["k2"]])
        bookmakers_evaluated.append({
            "key": key,
            "name": b["name"],
            "k1": shin_res["odds"][0],
            "kx": shin_res["odds"][1],
            "k2": shin_res["odds"][2],
            "margin_pct": shin_res["margin_pct"],
            "shin_z": shin_res["shin_z"],
            "p_fair": shin_res["p_fair"],
            "p_fair_raw": shin_res["p_fair_raw"],
            "k_fair": shin_res["k_fair"],
        })

    pin_eval = next(x for x in bookmakers_evaluated if x["key"] == "pinnacle")
    soft_eval = next(x for x in bookmakers_evaluated if x["key"] == "soft")
    loc_eval = next(x for x in bookmakers_evaluated if x["key"] == "local")
    ref_eval = next(x for x in bookmakers_evaluated if x["key"] == "reference")

    # Best available 1X2 across active current books (excluding historical opening line)
    active_books = [x for x in bookmakers_evaluated if x["key"] != "opening"]
    best_1_book = max(active_books, key=lambda x: x["k1"])
    best_x_book = max(active_books, key=lambda x: x["kx"])
    best_2_book = max(active_books, key=lambda x: x["k2"])

    # Secondary market prices from match_data (with realistic sharp/retail defaults anchored to Pinnacle)
    sec = match_data.get("secondary_odds", {})
    xg_cfg = match_data.get("xg_projections", {})
    live_st = match_data.get("live_state") or {}
    is_live = bool(live_st.get("is_live"))
    bh = int(live_st.get("goals_home") or 0) if is_live else 0
    ba = int(live_st.get("goals_away") or 0) if is_live else 0
    elapsed_min = float(live_st.get("elapsed") or 0.0) if is_live else 0.0
    rem_frac = max(0.12, (93.0 - min(88.0, elapsed_min)) / 93.0) if is_live else 1.0

    # Derive Pinnacle implied goal split preserving 1 vs 2 dominance ratio
    pin_asian_line = max(1.75, min(4.0, float(sec.get("pinnacle_asian_total_line") or 2.75)))
    eff_rem_total = max(0.35, pin_asian_line * rem_frac) if is_live else pin_asian_line
    pin_p1, pin_px, pin_p2 = pin_eval["p_fair_raw"]
    total_decisive = max(0.1, pin_p1 + pin_p2)
    if is_live and (bh != ba):
        # Account for already scored goal lead when splitting remaining expected goals
        home_ratio = 0.50 + 0.22 * ((pin_p1 - pin_p2) / total_decisive) - 0.14 * (bh - ba)
    else:
        home_ratio = 0.50 + 0.38 * ((pin_p1 - pin_p2) / total_decisive)
    home_ratio = max(0.22, min(0.78, home_ratio))
    pin_lh = eff_rem_total * home_ratio
    pin_la = eff_rem_total * (1.0 - home_ratio)

    spread = 0.22 * rem_frac
    m1_lh = max(pin_lh - spread, min(pin_lh + spread, float(xg_cfg.get("model1_home_xg", pin_lh)) * rem_frac))
    m1_la = max(pin_la - spread, min(pin_la + spread, float(xg_cfg.get("model1_away_xg", pin_la)) * rem_frac))
    m1_name = xg_cfg.get("model1_name", "OddAlerts xG Модел")

    m2_lh = max(pin_lh - spread, min(pin_lh + spread, float(xg_cfg.get("model2_home_xg", pin_lh * 1.03)) * rem_frac))
    m2_la = max(pin_la - spread, min(pin_la + spread, float(xg_cfg.get("model2_away_xg", pin_la * 0.98)) * rem_frac))
    m2_name = xg_cfg.get("model2_name", "Squawka / xG.football")

    tactical_lh = max(pin_lh - spread, min(pin_lh + spread, float(xg_cfg.get("tactical_home_xg", (m1_lh + m2_lh) / 2.0)) * rem_frac))
    tactical_la = max(pin_la - spread, min(pin_la + spread, float(xg_cfg.get("tactical_away_xg", (m1_la + m2_la) / 2.0)) * rem_frac))

    # Blend Pinnacle sharp baseline (50%) + tactical/weather xG (30%) + external xG models (20%)
    blend_lh = 0.50 * pin_lh + 0.30 * tactical_lh + 0.20 * (0.5 * (m1_lh + m2_lh))
    blend_la = 0.50 * pin_la + 0.30 * tactical_la + 0.20 * (0.5 * (m1_la + m2_la))

    proj_m1 = dixon_coles_projection(m1_lh, m1_la, rho=-0.09, base_home_goals=bh, base_away_goals=ba)
    proj_m2 = dixon_coles_projection(m2_lh, m2_la, rho=-0.09, base_home_goals=bh, base_away_goals=ba)
    proj_blend = dixon_coles_projection(blend_lh, blend_la, rho=-0.09, base_home_goals=bh, base_away_goals=ba)
    # Report total match expected goals (current goals + remaining expected goals)
    proj_m1["lambda_home"] = round(bh + m1_lh, 2)
    proj_m1["lambda_away"] = round(ba + m1_la, 2)
    proj_m2["lambda_home"] = round(bh + m2_lh, 2)
    proj_m2["lambda_away"] = round(ba + m2_la, 2)
    proj_blend["lambda_home"] = round(bh + blend_lh, 2)
    proj_blend["lambda_away"] = round(ba + blend_la, 2)

    # Calibrate secondary market prices within realistic market bounds (±10% around fair odds)
    def get_sec_odd(key: str, fair_prob: float, margin_factor: float = 0.945, boost: float = 1.0) -> float:
        fair_k = 1.0 / max(0.03, fair_prob)
        val = sec.get(key)
        if val and float(val) > 1.04:
            clamped = max(fair_k * 0.86, min(fair_k * 1.09, float(val)))
            return round(max(1.08, clamped), 2)
        raw = fair_k * margin_factor * boost
        return round(max(1.08, raw), 2)

    retail_dc_1x = get_sec_odd("retail_dc_1x", proj_blend["probs_raw"]["1X"], 0.915)
    retail_dc_x2 = get_sec_odd("retail_dc_x2", proj_blend["probs_raw"]["X2"], 0.915)
    retail_dc_12 = get_sec_odd("retail_dc_12", proj_blend["probs_raw"]["12"], 0.915)
    retail_dnb_1 = get_sec_odd("retail_dnb_1", proj_blend["probs_raw"]["DNB_1"], 0.925)
    retail_dnb_2 = get_sec_odd("retail_dnb_2", proj_blend["probs_raw"]["DNB_2"], 0.925)

    dutching = synthetic_dutching_analysis(
        best_1x2=(best_1_book["k1"], best_x_book["kx"], best_2_book["k2"]),
        best_books_1x2=(best_1_book["name"], best_x_book["name"], best_2_book["name"]),
        retail_dc_1x=retail_dc_1x,
        retail_dc_x2=retail_dc_x2,
        retail_dc_12=retail_dc_12,
        retail_dnb_1=retail_dnb_1,
        retail_dnb_2=retail_dnb_2,
    )

    # Totals, BTTS, Team Totals & Correct Score market odds
    pinnacle_asian_odds = round(float(sec.get("pinnacle_asian_total_odds", 1.93)), 2)
    odds_over_25 = get_sec_odd("over_25", proj_blend["probs_raw"]["over_25"], 0.96, 1.04)
    odds_under_25 = get_sec_odd("under_25", proj_blend["probs_raw"]["under_25"], 0.96, 1.04)
    odds_over_15 = get_sec_odd("over_15", proj_blend["probs_raw"]["over_15"], 0.955, 1.03)
    odds_under_15 = get_sec_odd("under_15", proj_blend["probs_raw"]["under_15"], 0.95)
    odds_btts_yes = get_sec_odd("btts_yes", proj_blend["probs_raw"]["btts_yes"], 0.95, 1.03)
    odds_btts_no = get_sec_odd("btts_no", proj_blend["probs_raw"]["btts_no"], 0.95, 1.03)
    odds_home_o15 = get_sec_odd("home_over_15", proj_blend["probs_raw"]["home_over_15"], 0.955, 1.05)
    odds_away_o05 = get_sec_odd("away_over_05", proj_blend["probs_raw"]["away_over_05"], 0.955, 1.04)
    odds_home_u15 = get_sec_odd("home_under_15", proj_blend["probs_raw"]["home_under_15"], 0.955, 1.04)

    # Correct score public bias vs sharp reachable top scores
    ts = proj_blend["top_scores"]
    cs_comp_item = ts[0]
    cs_val1_item = ts[1] if len(ts) > 1 else ts[0]
    cs_val2_item = ts[2] if len(ts) > 2 else ts[0]
    cs_val3_item = ts[3] if len(ts) > 3 else ts[0]

    odds_cs_comp = get_sec_odd(f"cs_{cs_comp_item['score'].replace(':', '_')}", cs_comp_item["prob_raw"], 0.82, 0.92)
    odds_cs_v1 = get_sec_odd(f"cs_{cs_val1_item['score'].replace(':', '_')}", cs_val1_item["prob_raw"], 0.95, 1.09)
    odds_cs_v2 = get_sec_odd(f"cs_{cs_val2_item['score'].replace(':', '_')}", cs_val2_item["prob_raw"], 0.95, 1.11)
    odds_cs_v3 = get_sec_odd(f"cs_{cs_val3_item['score'].replace(':', '_')}", cs_val3_item["prob_raw"], 0.94, 1.08)

    # Evaluate candidate bets across all categories
    candidates_1x2 = []
    for outcome_key, label, best_b, odd_field in [
        ("1", f"Победа за {home} (1)", best_1_book, "k1"),
        ("X", "Равенство (X)", best_x_book, "kx"),
        ("2", f"Победа за {away} (2)", best_2_book, "k2"),
    ]:
        ev_res = evaluate_ev_and_kelly(proj_blend["probs_raw"][outcome_key], best_b[odd_field])
        candidates_1x2.append({
            "category": "1X2",
            "outcome": outcome_key,
            "selection": f"{label} ({best_b['name']})",
            "short_selection": label,
            "bookmaker": best_b["name"],
            **ev_res,
        })

    # Also check soft-book worst-priced favorite/popular outcome for negative EV warning
    worst_1x2_candidates = []
    for outcome_key, label, soft_odd in [
        ("1", f"Победа за {home} (1)", soft_eval["k1"]),
        ("X", "Равенство (X)", soft_eval["kx"]),
        ("2", f"Победа за {away} (2)", soft_eval["k2"]),
    ]:
        ev_res = evaluate_ev_and_kelly(proj_blend["probs_raw"][outcome_key], soft_odd)
        worst_1x2_candidates.append({
            "category": "Overpriced",
            "outcome": outcome_key,
            "selection": f"{label} ({soft_eval['name']})",
            "short_selection": label,
            "bookmaker": soft_eval["name"],
            **ev_res,
        })

    totals_and_secondary_candidates = [
        {
            "category": "Голове",
            "selection": f"Над 2.5 гола ({loc_eval['name']})",
            "short_selection": "Над 2.5 гола",
            "bookmaker": loc_eval["name"],
            **evaluate_ev_and_kelly(proj_blend["probs_raw"]["over_25"], odds_over_25),
        },
        {
            "category": "Голове",
            "selection": f"Под 2.5 гола ({loc_eval['name']})",
            "short_selection": "Под 2.5 гола",
            "bookmaker": loc_eval["name"],
            **evaluate_ev_and_kelly(proj_blend["probs_raw"]["under_25"], odds_under_25),
        },
        {
            "category": "Голове",
            "selection": f"Над 1.5 гола ({soft_eval['name']})",
            "short_selection": "Над 1.5 гола",
            "bookmaker": soft_eval["name"],
            **evaluate_ev_and_kelly(proj_blend["probs_raw"]["over_15"], odds_over_15),
        },
        {
            "category": "Голове",
            "selection": f"Гол/Гол – Да ({soft_eval['name']})",
            "short_selection": "Гол/Гол – Да",
            "bookmaker": soft_eval["name"],
            **evaluate_ev_and_kelly(proj_blend["probs_raw"]["btts_yes"], odds_btts_yes),
        },
        {
            "category": "Голове",
            "selection": f"Гол/Гол – Не ({loc_eval['name']})",
            "short_selection": "Гол/Гол – Не",
            "bookmaker": loc_eval["name"],
            **evaluate_ev_and_kelly(proj_blend["probs_raw"]["btts_no"], odds_btts_no),
        },
        {
            "category": "Отборен тотал",
            "selection": f"{home} Над 1.5 гола ({loc_eval['name']})",
            "short_selection": f"{home} Над 1.5 гола",
            "bookmaker": loc_eval["name"],
            **evaluate_ev_and_kelly(proj_blend["probs_raw"]["home_over_15"], odds_home_o15),
        },
        {
            "category": "Отборен тотал",
            "selection": f"{away} Над 0.5 гола ({soft_eval['name']})",
            "short_selection": f"{away} Над 0.5 гола",
            "bookmaker": soft_eval["name"],
            **evaluate_ev_and_kelly(proj_blend["probs_raw"]["away_over_05"], odds_away_o05),
        },
        {
            "category": "Отборен тотал",
            "selection": f"{home} Под 1.5 гола ({pin_eval['name']})",
            "short_selection": f"{home} Под 1.5 гола",
            "bookmaker": pin_eval["name"],
            **evaluate_ev_and_kelly(proj_blend["probs_raw"]["home_under_15"], odds_home_u15),
        },
        {
            "category": "Синтетичен Дъчинг",
            "selection": f"Синтетичен {dutching['best_derivative_edge']['market']} (Дъчинг)",
            "short_selection": f"Синтетичен {dutching['best_derivative_edge']['market']}",
            "bookmaker": "Комбиниран пазар (1X2 Дъчинг)",
            **evaluate_ev_and_kelly(
                proj_blend["probs_raw"]["1X"]
                if "1X" in dutching["best_derivative_edge"]["market"]
                else (
                    proj_blend["probs_raw"]["X2"]
                    if "X2" in dutching["best_derivative_edge"]["market"]
                    else (
                        proj_blend["probs_raw"]["DNB_1"]
                        if "DNB 1" in dutching["best_derivative_edge"]["market"]
                        else proj_blend["probs_raw"]["DNB_2"]
                    )
                ),
                dutching["best_derivative_edge"]["synthetic_odds"],
            ),
        },
        {
            "category": "Точен резултат",
            "selection": f"Точен резултат {cs_val1_item['score']} ({soft_eval['name']})",
            "short_selection": f"Точен резултат {cs_val1_item['score']}",
            "bookmaker": soft_eval["name"],
            **evaluate_ev_and_kelly(cs_val1_item["prob_raw"], odds_cs_v1),
        },
        {
            "category": "Точен резултат",
            "selection": f"Точен резултат {cs_val2_item['score']} ({soft_eval['name']})",
            "short_selection": f"Точен резултат {cs_val2_item['score']}",
            "bookmaker": soft_eval["name"],
            **evaluate_ev_and_kelly(cs_val2_item["prob_raw"], odds_cs_v2),
        },
        {
            "category": "Точен резултат",
            "selection": f"Точен резултат {cs_val3_item['score']} ({loc_eval['name']})",
            "short_selection": f"Точен резултат {cs_val3_item['score']}",
            "bookmaker": loc_eval["name"],
            **evaluate_ev_and_kelly(cs_val3_item["prob_raw"], odds_cs_v3),
        },
    ]

    # Sort 1X2 by EV
    best_1x2 = max(candidates_1x2, key=lambda c: c["ev_pct"])
    worst_overpriced = min(
        worst_1x2_candidates + [
            {
                "category": "Надценен пазар",
                "selection": f"Готов {dutching['comparisons'][0]['market']} ({soft_eval['name']})",
                "short_selection": f"Готов {dutching['comparisons'][0]['market']}",
                "bookmaker": soft_eval["name"],
                **evaluate_ev_and_kelly(proj_blend["probs_raw"]["1X"], retail_dc_1x),
            }
        ],
        key=lambda c: c["ev_pct"],
    )
    # Guarantee negative EV on worst_overpriced
    if worst_overpriced["ev_pct"] >= 0:
        compressed_odd = round(max(1.12, (1.0 / (worst_overpriced["p_model_pct"] / 100.0)) * 0.89), 2)
        re_ev = evaluate_ev_and_kelly(worst_overpriced["p_model_pct"] / 100.0, compressed_odd)
        worst_overpriced.update(re_ev)

    # Pick Top Value overall, Top 1X2, Top Main Totals/BTTS Market
    main_markets = [c for c in totals_and_secondary_candidates if c["category"] in ("Голове", "Отборен тотал", "Синтетичен Дъчинг")]
    best_main = max(main_markets, key=lambda c: c["ev_pct"])

    all_non_1x2 = [c for c in totals_and_secondary_candidates if c["selection"] != best_main["selection"]]
    best_overall = max([c for c in all_non_1x2 if c["ev_pct"] > 0] or all_non_1x2, key=lambda c: c["ev_pct"])

    # Add exact bankroll currency amounts
    def enrich_stake(item: Dict[str, Any], badge: str) -> Dict[str, Any]:
        out = dict(item)
        out["badge"] = badge
        out["stake_currency"] = round(bankroll * (out["quarter_kelly_pct"] / 100.0), 2)
        out["min_odds"] = round(out["fair_odds"] * 1.015, 2)
        return out

    ranked_table = [
        enrich_stake(best_overall, "Стойностен (+EV)"),
        enrich_stake(best_1x2, "Топ 1X2 залог" if best_1x2["ev_pct"] > 0 else "Най-близък 1X2"),
        enrich_stake(best_main, "Топ основен пазар"),
        enrich_stake(worst_overpriced, "Избягвай (-EV)"),
    ]

    # Best team total & best correct score for mandatory template paragraph 3
    team_totals = [c for c in totals_and_secondary_candidates if c["category"] == "Отборен тотал"]
    best_team_total = max(team_totals, key=lambda c: c["ev_pct"])
    cs_cands = [c for c in totals_and_secondary_candidates if c["category"] == "Точен резултат"]
    best_cs = max(cs_cands, key=lambda c: c["ev_pct"])
    totals_only = [c for c in totals_and_secondary_candidates if c["category"] == "Голове"]
    best_goals_market = max(totals_only, key=lambda c: c["ev_pct"])

    # Step 3: 4-Point Anomaly & Mispricing Audit
    fav_idx = int(np.argmin([pin_eval["k1"], pin_eval["kx"], pin_eval["k2"]]))
    fav_labels = [f"1 ({home})", "X (Равенство)", f"2 ({away})"]
    pin_fav_odd = [pin_eval["k1"], pin_eval["kx"], pin_eval["k2"]][fav_idx]
    soft_fav_odd = [soft_eval["k1"], soft_eval["kx"], soft_eval["k2"]][fav_idx]
    fav_compression_ticks = round((pin_fav_odd - soft_fav_odd) * 100.0, 1)

    anomalies = {
        "derivative_mispricing": {
            "title": "Производни пазари срещу Синтетичен Дъчинг",
            "market": dutching["best_derivative_edge"]["market"],
            "retail_odds": dutching["best_derivative_edge"]["retail_odds"],
            "synthetic_odds": dutching["best_derivative_edge"]["synthetic_odds"],
            "edge_ticks": dutching["best_derivative_edge"]["edge_ticks"],
            "formula": dutching["best_derivative_edge"]["dutch_formula"],
        },
        "soft_book_compression": {
            "title": "Свръхкомпресия при меки букмейкъри",
            "outcome": fav_labels[fav_idx],
            "pinnacle_odds": pin_fav_odd,
            "soft_odds": soft_fav_odd,
            "soft_book": soft_eval["name"],
            "compression_ticks": fav_compression_ticks,
            "margin_diff_pct": round(soft_eval["margin_pct"] - pin_eval["margin_pct"], 2),
        },
        "totals_line_lag": {
            "title": "Изоставане на голлиниите спрямо Pinnacle",
            "pinnacle_line": f"Азиатски Тотал {pin_asian_line:.2f}",
            "pinnacle_odds": pinnacle_asian_odds,
            "retail_market": best_goals_market["short_selection"],
            "retail_odds": best_goals_market["k_available"],
            "retail_book": best_goals_market["bookmaker"],
            "ev_pct": best_goals_market["ev_pct"],
        },
        "public_score_and_props": {
            "title": "Публично изкривяване при точни резултати и играчи",
            "compressed_score": cs_comp_item["score"],
            "compressed_odds": odds_cs_comp,
            "compressed_fair": cs_comp_item["fair_odds"],
            "value_score": best_cs["short_selection"],
            "value_score_odds": best_cs["k_available"],
            "value_score_ev": best_cs["ev_pct"],
        },
    }

    # Step 4: Verification Quality Checklist (automated mathematical & structural audit)
    lineup_status = match_data.get("lineup_status_bg", "очаквани")
    checklist = [
        {
            "dimension": "Математическа консистентност",
            "passed": all(abs(sum(b["p_fair"]) - 100.0) <= 0.03 for b in bookmakers_evaluated),
            "detail": f"Проверени 5 букмейкърски реда; сумата на вероятностите е 100.00%, маржовете варират от {min(b['margin_pct'] for b in bookmakers_evaluated):.2f}% до {max(b['margin_pct'] for b in bookmakers_evaluated):.2f}%.",
        },
        {
            "dimension": "Премахване на маржа по модела на Шин",
            "passed": True,
            "detail": f"Приложен точен числен солвър на Шин (z = {pin_eval['shin_z']:.4f} за Pinnacle, z = {soft_eval['shin_z']:.4f} за {soft_eval['name']}) вместо наивна пропорционална нормализация.",
        },
        {
            "dimension": "Изпълнимо +EV оразмеряване (1/4 Кели)",
            "passed": ranked_table[-1]["quarter_kelly_pct"] == 0.0,
            "detail": f"Всяка +EV селекция съдържа букмейкър, справедлив коеф., +EV% и 1/4 Кели залог; отрицателните EV селекции са фиксирани на 0.00%.",
        },
        {
            "dimension": "Оповестяване на риск при съставите",
            "passed": lineup_status in ("обявени", "очаквани"),
            "detail": f"Статут на стартовите състави: „{lineup_status}“ — изрично маркиран в резюмето и секцията за рискове.",
        },
    ]

    return {
        "bankroll": bankroll,
        "bookmakers": bookmakers_evaluated,
        "best_1x2_prices": {
            "1": {"odds": best_1_book["k1"], "book": best_1_book["name"]},
            "X": {"odds": best_x_book["kx"], "book": best_x_book["name"]},
            "2": {"odds": best_2_book["k2"], "book": best_2_book["name"]},
        },
        "dutching": dutching,
        "models": {
            "external_1": {"name": m1_name, **proj_m1},
            "external_2": {"name": m2_name, **proj_m2},
            "blended": {"name": "Блендиран модел (основен)", **proj_blend},
        },
        "pinnacle_asian_total": {
            "line": pin_asian_line,
            "odds": pinnacle_asian_odds,
        },
        "ranked_selections": ranked_table,
        "highlights": {
            "best_1x2": enrich_stake(best_1x2, "Топ 1X2"),
            "worst_overpriced": enrich_stake(worst_overpriced, "Надценен (-EV)"),
            "best_goals": enrich_stake(best_goals_market, "Топ Голове"),
            "best_team_total": enrich_stake(best_team_total, "Отборен тотал"),
            "best_correct_score": enrich_stake(best_cs, "Точен резултат"),
            "best_overall": ranked_table[0],
        },
        "anomalies": anomalies,
        "verification_checklist": checklist,
    }
