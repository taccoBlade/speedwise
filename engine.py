"""Pure deterministic engineering logic for SPEEDWISE (zero UI dependencies)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent
DATA_DIR = REPO_ROOT / "data"
OBSERVED_DIR = DATA_DIR / "observed"
SOURCED_DIR = DATA_DIR / "sourced"
TEMPLATE_CSV_NAME = "template_speed_trap.csv"

PROVENANCE_TAGS = ("OBSERVED", "SOURCED", "DERIVED")

ROAD_CLASSES = ["NH", "SH", "ODR", "PMGSY"]
ZONES = ["Upstream", "Gateway", "Settlement Core", "Exit"]
DIRECTIONS = ["Approach", "Departure"]
VEHICLE_CLASSES = ["Car/SUV", "2W", "HGV/Bus", "Agri/3W/Cycle"]
LIGHT_WEATHER_OPTIONS = ["Day/Clear", "Night/Glare", "Rain/Wet", "Fog"]
VANTAGES = ["Overbridge/Elevated", "Footpath/Setback", "Fixed Video Timestamp"]
DEMAND_LEVELS = ["Low", "Moderate", "High"]

REQUIRED_OBSERVED_COLS = [
    "stretch_name",
    "road_class",
    "zone",
    "direction",
    "vehicle_class",
    "trap_length_m",
    "delta_t_s",
    "light_weather",
    "vantage",
]

OBSERVED_EXPORT_COLS = [
    "record_id",
    "timestamp_iso",
    "stretch_name",
    "road_class",
    "chainage_or_gps",
    "zone",
    "direction",
    "vehicle_class",
    "trap_length_m",
    "delta_t_s",
    "speed_kmh",
    "v_low_kmh",
    "v_high_kmh",
    "error_pct",
    "light_weather",
    "vantage",
    "video_or_photo_ref",
    "notes",
    "provenance",
    "run_id",
]

REACTION_TIME_ERR_S = 0.2
LAMM_GOOD_MAX = 10.0
LAMM_FAIR_MAX = 20.0
GATEWAY_REBOUND_THRESHOLD = 10.0
MIN_RECOMMENDED_N = 30
OUTLIER_LOW_KMH = 2.0
OUTLIER_HIGH_KMH = 180.0
SHORT_TRAP_THRESHOLD_M = 50.0
SHORT_TRAP_SPEED_LIMIT_KMH = 70.0
NILSSON_EXP_LOW = 3.6
NILSSON_EXP_ORIGINAL = 4.0
NILSSON_EXP_ELVIK_RURAL = 4.1
NILSSON_EXP_HIGH = 4.5
ROSEN_SANDER_A = 6.9
ROSEN_SANDER_B = 0.090

FAILURE_MODE_MATRIX = [
    {
        "condition": "At Night",
        "failure": (
            "Headlight glare and low contrast degrade manual IN/OUT trap timing "
            "accuracy beyond ±0.2 s; unlit horizontal deflections and islands become "
            "night fixed-object crash traps; worn paint loses retroreflectivity."
        ),
        "mitigation": (
            "App flags Night/Glare rows as higher-uncertainty and warns if >25% of "
            "sample is at night; Red-Card screener vetoes unlit chicanes and requires "
            "bundled lighting (T9) + retroreflective signs/studs (T5/T6)."
        ),
    },
    {
        "condition": "In Rain / Monsoon",
        "failure": (
            "Wet thermoplastic transverse bars and rumble strips reduce 2-wheeler "
            "tire friction and increase braking/skid risk; poor cross-drainage turns "
            "speed tables and humps into ponding/flood hazards."
        ),
        "mitigation": (
            "Mandatory weather tag on every speed log; wet-skid texture warnings on "
            "T4/T7; Red-Card/Conditional gate blocks vertical calming (T1/T2/T3) "
            "until cross-drainage adequacy is confirmed."
        ),
    },
    {
        "condition": "On Rural Roads",
        "failure": (
            "Eroded or unpaved shoulders allow drivers (especially 2W/tractors) to "
            "bypass humps, rumble strips, and chicanes off-road; stray cattle and "
            "seasonal farm traffic skew small samples; grid power & internet may be absent."
        ),
        "mitigation": (
            "Fully offline CSV + trap-timer workflow; unpaved shoulder-bypass risk "
            "check flags treatments needing edge curbing/hardening; solar-passive "
            "delineation (T5/T6) prioritized over grid-dependent devices."
        ),
    },
]

CITATION_LIST = [
    (
        "MoRTH (Road Accidents in India 2023 & 2024; 2025 PDF listed)",
        "data/sourced/morth_baseline_2023_2024.csv (2023/2024/2025 official PDF URLs verified on https://morth.gov.in/#/documents/reports/details/Road%20Accidents%20in%20India). Preserve exact verification_status flags.",
    ),
    (
        "CPWD DSR Civil 2023 & Electrical 2025 (Official PDFs + Mirror)",
        "data/sourced/cpwd_dsr_road_safety_rates.csv (18 items cross-checked across mirrors) & official PDFs/Cost Index OMs verified on cpwd.gov.in (Delhi PAR-2025 BCI: 97 on 01.10.2025, 101 on 01.04.2026, 111 on 01.10.2026 — rebase before applying to DSR 2023).",
    ),
    (
        "IRC:99-2018",
        "Guidelines for Traffic Calming Measures in Urban and Rural Areas (First Revision). Verified in official PDF: Cl. 2.3.3.3 (p. 9), 2.3.3.4 (p. 10), 2.4.2 (p. 16), 3.1.1.1/Table 3.1 (p. 21), Table 3.2 (p. 21), 3.1.3 (p. 25), 3.6.4 (p. 30).",
    ),
    (
        "IRC:67-2012 (Third Revision; 2022 4th Rev. also exists)",
        "Code of Practice for Road Signs. Verified in official irc.gov.in.067.2012.pdf: Cl. 6.9 (p. 19: Type A 5 yr / B 7 yr / C 10 yr warranty) & Cl. 12.4 (p. 23: 2 yr repaint).",
    ),
    (
        "IRC:35-2015",
        "Code of Practice for Road Markings (Second Revision). Verified in official PDF: Cl. 2.2 (p. 4: 2-3 yr life), Cl. 4.5 (p. 17), Sec. 5 (pp. 24-25, 31), Cl. 11.1-11.3 (p. 71), Tables 15.1-15.3 (p. 96), Cl. 16.1 (p. 97).",
    ),
    (
        "IRC:103-2022 (Second Revision, June 2022)",
        "Guidelines for Pedestrian Facilities. Verified verbatim from attached PDF: Table 3 lighting (p. 20: 25-30 lux, ~3x height spacing), Cl. 6.7.1 tabletop & refuge (pp. 23-25: 1:8 ramp, min 1.2 m ped / 2.0 m cyclist), Sec. 7 (p. 34), Sec. 11 school zone (<20 km/h, 50 m buffer, 4 m tabletop, pp. 37-38), Sec. 13 1-2 wk trial (p. 40), Annx. 2 PV2 warrants (pp. 45-48), Annx. 6 Type XI fluor. yellow-green signage (p. 61).",
    ),
    (
        "IRC:SP:88-2019",
        "Manual on Road Safety Audit (First Revision), Indian Roads Congress, New Delhi. Verify exact sub-clauses in official IRC PDF.",
    ),
    (
        "Nilsson (2004) & Elvik (2009, 2013)",
        "Power Model relating relative speed change to relative fatal-crash change (rural screening range n in [3.6, 4.5]; Elvik 2009 TØI Report 1034/2009 rural fatal best estimate n = 4.1).",
    ),
    (
        "Lamm, Psarianos & Mailaender (1999)",
        "Highway Design and Traffic Safety Engineering Handbook (McGraw-Hill): Safety Criterion II (|ΔV85| ≤ 10 Good, 10–20 Fair, >20 km/h Poor).",
    ),
    (
        "Rosén & Sander (2009) / WHO Speed Guidance",
        "Pedestrian fatality risk as a function of car impact speed, Accident Analysis & Prevention 41(3), 536–542 (DOI: 10.1016/j.aap.2009.02.002); P(v) = 1 / (1 + exp(6.9 - 0.090·v)). Also compare Tefft (2013), DOI: 10.1016/j.aap.2012.07.022.",
    ),
    (
        "State PWD / R&B SoR PDF",
        "Swappable unit rates (data/sourced/sor_rates_template.csv) remain PENDING_VERIFICATION until populated with verified official SoR rates, item codes, pages, and effective dates.",
    ),
    (
        "Open-Source Software Stack",
        "Python, Streamlit, Pandas, NumPy, Plotly, ReportLab, Pytest (Pillow used transitively for optional verification-photo embedding).",
    ),
]


def format_indian_number(val: float | None, decimals: int = 0) -> str:
    """Format a number using Indian digit grouping (e.g., 4,87,707)."""
    if val is None or not math.isfinite(val):
        return "—"
    neg = val < 0
    abs_val = abs(val)
    if decimals > 0:
        s_full = f"{abs_val:.{decimals}f}"
        int_part, frac_part = s_full.split(".")
    else:
        int_part, frac_part = str(int(round(abs_val))), ""
    if len(int_part) > 3:
        tail = int_part[-3:]
        head = int_part[:-3]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        formatted = ",".join(groups) + "," + tail
    else:
        formatted = int_part
    suffix = f".{frac_part}" if decimals > 0 else ""
    return f"{'-' if neg else ''}{formatted}{suffix}"


def format_inr(amount: float | None) -> str:
    """Format INR using Indian digit grouping without locale dependence."""
    if amount is None or not math.isfinite(amount):
        return "TBD (Unverified SoR)"
    return f"{'-' if amount < 0 else ''}₹{format_indian_number(abs(amount), decimals=0)}"


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return False
    return str(val).strip().lower() in {"true", "1", "yes", "y"}


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if s == "" or s.lower() in {"nan", "none", "null"}:
        return None
    try:
        out = float(s.replace(",", ""))
        return out if math.isfinite(out) else None
    except ValueError:
        return None


def compute_trap_speed(
    trap_length_m: float,
    delta_t_s: float,
    err_s: float = REACTION_TIME_ERR_S,
) -> dict[str, Any]:
    """Compute trap speed v = (d / Δt) × 3.6 and ±err_s reaction-time bounds."""
    d = float(trap_length_m)
    dt = float(delta_t_s)
    err = float(err_s)
    if not math.isfinite(d) or d <= 0:
        raise ValueError("Trap length (m) must be greater than 0.")
    if not math.isfinite(dt) or dt <= 0:
        raise ValueError("Elapsed time Δt (s) must be greater than 0.")
    if err < 0:
        raise ValueError("Error bound err_s must be non-negative.")

    speed_kmh = (d / dt) * 3.6
    v_low_kmh = (d / (dt + err)) * 3.6
    if dt > err:
        v_high_kmh: float | None = (d / (dt - err)) * 3.6
        max_dev = max(abs(v_high_kmh - speed_kmh), abs(speed_kmh - v_low_kmh))
        error_pct: float | None = (max_dev / speed_kmh) * 100.0
        high_uncertainty_dt = False
    else:
        v_high_kmh = None
        error_pct = None
        high_uncertainty_dt = True

    trap_too_short = d < SHORT_TRAP_THRESHOLD_M and speed_kmh > SHORT_TRAP_SPEED_LIMIT_KMH
    trap_warning = ""
    if trap_too_short:
        trap_warning = (
            f"Speed {speed_kmh:.1f} km/h exceeds {SHORT_TRAP_SPEED_LIMIT_KMH:.0f} km/h "
            f"on a {d:.0f} m trap; increase trap length to 50 m+ to lower ±{err:.1f} s timing error."
        )
    if high_uncertainty_dt:
        extra = f"Elapsed time ({dt:.2f} s) is ≤ ±{err:.1f} s reaction bound; upper speed bound is unbounded."
        trap_warning = f"{trap_warning} {extra}".strip()

    outlier_flag = speed_kmh > OUTLIER_HIGH_KMH or speed_kmh < OUTLIER_LOW_KMH
    return {
        "speed_kmh": round(speed_kmh, 2),
        "v_low_kmh": round(v_low_kmh, 2),
        "v_high_kmh": round(v_high_kmh, 2) if v_high_kmh is not None else None,
        "error_pct": round(error_pct, 2) if error_pct is not None else None,
        "trap_too_short": trap_too_short,
        "high_uncertainty_dt": high_uncertainty_dt,
        "outlier_flag": outlier_flag,
        "trap_warning": trap_warning,
    }


def discover_observed_csvs(observed_dir: Path = OBSERVED_DIR) -> list[Path]:
    """List real observed CSV files, excluding the header-only template."""
    if not observed_dir.exists():
        return []
    return sorted(
        p
        for p in observed_dir.glob("*.csv")
        if p.is_file() and p.name.lower() != TEMPLATE_CSV_NAME.lower()
    )


def load_treatments(path: Path = SOURCED_DIR / "irc99_treatments.csv") -> pd.DataFrame:
    return pd.read_csv(path, dtype=str).fillna("")


def load_sor_rates(path: Path = SOURCED_DIR / "sor_rates_template.csv") -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str).fillna("")
    # Keep numeric columns typed nicely for Streamlit editing while preserving blanks as NaN.
    for col in ("capital_inr", "annual_om_inr", "replacement_years", "replacement_inr"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if "verified_flag" in df.columns:
        df["verified_flag"] = df["verified_flag"].apply(_parse_bool)
    return df


def load_morth_baseline(path: Path = SOURCED_DIR / "morth_baseline_schema.csv") -> pd.DataFrame:
    return pd.read_csv(path, dtype=str).fillna("")


DSR_TREATMENT_MAP: dict[str, str] = {
    "16.62": "T4;T9",
    "16.48.1": "T4",
    "16.50": "T6",
    "16.59.1": "T5",
    "16.59.2": "T5",
    "16.60.1": "T5",
    "16.61": "T5",
    "16.63": "T9",
    "16.65": "T9",
    "16.68": "T8",
    "16.69": "T3;T8",
    "16.75": "T3",
    "16.90": "T8",
    "8.21.1": "T9",
    "8.20.1": "T9",
    "8.20.5": "T9",
    "12.3.1": "T9",
    "12.3.2": "T9",
}

NON_DSR_MARKET_ITEMS: list[dict[str, Any]] = [
    {
        "intervention_label": "Standalone Solar Flashing Warning Blinker (enter verified market quote)",
        "schedule_doc": "Market Quote Required",
        "item_code": "NON_DSR_MARKET_RATE",
        "chapter": "Non-DSR Item",
        "unit": "Each",
        "rate_inr": np.nan,
        "annual_om_inr_status": "NOT_IN_DSR_ENTER_VERIFIED_ESTIMATE",
        "replacement_years_status": "NOT_IN_DSR_ENTER_VERIFIED_ESTIMATE",
        "item_description_verbatim": "Standalone solar LED warning blinker assembly — absent from CPWD DSR 2023 Ch.16 / 2025 Ch.8 & 12; enter verified vendor/SoR quote only.",
        "source_url": "",
        "verification_note": "NON_DSR_MARKET_RATE — leave blank until verified vendor/state SoR quote is entered.",
        "mapped_treatments": "T6",
        "is_non_dsr": True,
    },
    {
        "intervention_label": "Rubber / Preformed Approach Rumble Strips (enter verified market quote)",
        "schedule_doc": "Market Quote Required",
        "item_code": "NON_DSR_MARKET_RATE",
        "chapter": "Non-DSR Item",
        "unit": "rm/set",
        "rate_inr": np.nan,
        "annual_om_inr_status": "NOT_IN_DSR_ENTER_VERIFIED_ESTIMATE",
        "replacement_years_status": "NOT_IN_DSR_ENTER_VERIFIED_ESTIMATE",
        "item_description_verbatim": "Preformed rubber/elastomeric approach rumble strip set — absent from CPWD DSR 2023 Ch.16; enter verified vendor/SoR quote only.",
        "source_url": "",
        "verification_note": "NON_DSR_MARKET_RATE — leave blank until verified vendor/state SoR quote is entered.",
        "mapped_treatments": "T7",
        "is_non_dsr": True,
    },
]


def load_morth_2023_2024(path: Path = SOURCED_DIR / "morth_baseline_2023_2024.csv") -> pd.DataFrame:
    """Load the verified MoRTH 2023 vs 2024 baseline table preserving exact verification_status."""
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, dtype=str).fillna("")
    for col in ("value_2023", "value_2024"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def load_cpwd_dsr_rates(
    path: Path = SOURCED_DIR / "cpwd_dsr_road_safety_rates.csv",
    include_non_dsr_placeholders: bool = True,
) -> pd.DataFrame:
    """Load all real CPWD DSR items verbatim plus optional NON_DSR_MARKET_RATE blank quote rows."""
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, dtype=str).fillna("")
    df["rate_inr"] = pd.to_numeric(df["rate_inr"], errors="coerce")
    df["mapped_treatments"] = df["item_code"].astype(str).str.strip().map(lambda c: DSR_TREATMENT_MAP.get(c, ""))
    df["is_non_dsr"] = False
    if include_non_dsr_placeholders:
        df = pd.concat([df, pd.DataFrame(NON_DSR_MARKET_ITEMS)], ignore_index=True)
    # Editable BoQ / lifecycle columns kept zero / blank by default (NOT_IN_DSR_ENTER_VERIFIED_ESTIMATE).
    df["qty"] = 0.0
    df["annual_om_inr"] = np.nan
    df["replacement_years"] = np.nan
    df["replacement_inr"] = np.nan
    return df


def compute_abstract_of_cost(
    base_capital_inr: float | None,
    contingency_pct: float = 0.0,
    centages_pct: float = 0.0,
    gst_pct: float = 0.0,
) -> dict[str, Any]:
    """Compute transparent PWD Abstract-of-Cost line items from user-entered percentages (defaults 0%)."""
    for lbl, val in (("Contingency %", contingency_pct), ("Centages %", centages_pct), ("GST %", gst_pct)):
        v = float(val)
        if not math.isfinite(v) or v < 0 or v > 100:
            raise ValueError(f"{lbl} must be between 0 and 100.")
    if base_capital_inr is None or not math.isfinite(base_capital_inr):
        return {
            "available": False,
            "base_capital_inr": None,
            "contingency_pct": float(contingency_pct),
            "contingency_inr": None,
            "centages_pct": float(centages_pct),
            "centages_inr": None,
            "subtotal_pre_gst_inr": None,
            "gst_pct": float(gst_pct),
            "gst_inr": None,
            "grand_total_inr": None,
        }
    base = round(float(base_capital_inr), 2)
    cont = round(base * (float(contingency_pct) / 100.0), 2)
    cent = round(base * (float(centages_pct) / 100.0), 2)
    pre_gst = round(base + cont + cent, 2)
    gst = round(pre_gst * (float(gst_pct) / 100.0), 2)
    grand = round(pre_gst + gst, 2)
    return {
        "available": True,
        "base_capital_inr": base,
        "contingency_pct": float(contingency_pct),
        "contingency_inr": cont,
        "centages_pct": float(centages_pct),
        "centages_inr": cent,
        "subtotal_pre_gst_inr": pre_gst,
        "gst_pct": float(gst_pct),
        "gst_inr": gst,
        "grand_total_inr": grand,
    }


def compute_dsr_boq(
    dsr_df: pd.DataFrame,
    cost_index: float = 1.0,
    budget_cap_inr: float | None = None,
    vetoed_ids: list[str] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Compute Cost-Index-adjusted CPWD DSR BoQ totals with strict O&M TBD honesty gate."""
    ci = float(cost_index)
    if not math.isfinite(ci) or ci <= 0:
        raise ValueError("Regional Cost Index must be a positive number.")

    work = dsr_df.copy()
    if work.empty:
        return work, {
            "cost_index": ci,
            "budget_cap_inr": budget_cap_inr,
            "active_items": 0,
            "capital_total_inr": 0.0,
            "om_5yr_total_inr": None,
            "replacement_5yr_total_inr": None,
            "lifecycle_5yr_inr": None,
            "lifecycle_status": "No BoQ quantities entered (all qty = 0)",
            "within_budget": True if budget_cap_inr is not None else None,
            "unquoted_nonzero_items": [],
            "vetoed_selected_items": [],
            "om_missing_items": [],
        }

    veto_set = {str(v).strip() for v in (vetoed_ids or []) if str(v).strip()}
    adj_rates: list[float | None] = []
    cap_totals: list[float | None] = []
    lc_totals: list[float | None] = []
    lc_statuses: list[str] = []

    active_items = 0
    cap_sum = 0.0
    om_sum = 0.0
    rep_sum = 0.0
    unquoted_nonzero: list[str] = []
    om_missing: list[str] = []
    vetoed_selected: list[str] = []

    for _, row in work.iterrows():
        label = str(row.get("intervention_label", "")).strip()
        code = str(row.get("item_code", "")).strip()
        base_rate = _safe_float(row.get("rate_inr"))
        qty = _safe_float(row.get("qty")) or 0.0
        if qty < 0:
            qty = 0.0
        om = _safe_float(row.get("annual_om_inr"))
        rep_yr = _safe_float(row.get("replacement_years"))
        rep_amt = _safe_float(row.get("replacement_inr"))
        mapped = [t.strip() for t in str(row.get("mapped_treatments", "")).split(";") if t.strip()]

        is_non_dsr = _parse_bool(row.get("is_non_dsr")) or code == "NON_DSR_MARKET_RATE"
        # Regional Cost Index scales CPWD DSR base rates; user-entered market quotes stay at quote value if non-DSR.
        if base_rate is not None and base_rate >= 0:
            adj_rate = base_rate if is_non_dsr else round(base_rate * ci, 2)
        else:
            adj_rate = None
        adj_rates.append(adj_rate)

        if qty <= 0:
            cap_totals.append(0.0)
            lc_totals.append(None)
            lc_statuses.append("—")
            continue

        active_items += 1
        if mapped and all(t in veto_set for t in mapped):
            vetoed_selected.append(f"{code} ({label})")

        if adj_rate is None:
            cap_totals.append(None)
            lc_totals.append(None)
            lc_statuses.append("NON_DSR_MARKET_RATE — enter verified quote")
            unquoted_nonzero.append(label)
            continue

        cap_line = round(adj_rate * qty, 2)
        cap_totals.append(cap_line)
        cap_sum += cap_line

        rep_needs_amt = rep_yr is not None and 0 < rep_yr <= 5
        if om is None or om < 0 or (rep_needs_amt and (rep_amt is None or rep_amt < 0)):
            lc_totals.append(None)
            lc_statuses.append("Capital Only — O&M TBD")
            om_missing.append(code if not is_non_dsr else label)
        else:
            lc = compute_lifecycle_cost(
                capital_inr=cap_line,
                annual_om_inr=om * qty,
                replacement_years=rep_yr,
                replacement_inr=(rep_amt * qty) if rep_amt is not None else 0.0,
            )
            lc_totals.append(lc["lifecycle_total_inr"])
            lc_statuses.append("5-Yr Lifecycle Computed")
            om_sum += lc["om_total_inr"]
            rep_sum += lc["replacement_cost_inr"]

    work["adjusted_rate_inr"] = adj_rates
    work["capital_total_inr"] = cap_totals
    work["lifecycle_5yr_inr"] = lc_totals
    work["lifecycle_status"] = lc_statuses

    if active_items == 0:
        overall_lc_status = "No BoQ quantities entered (set qty > 0 to calculate totals)"
        overall_lc: float | None = None
        overall_cap: float | None = 0.0
        within_budget: bool | None = True if budget_cap_inr is not None else None
    elif unquoted_nonzero:
        overall_lc_status = f"Pending market quote for {len(unquoted_nonzero)} NON_DSR_MARKET_RATE item(s)"
        overall_lc = None
        overall_cap = round(cap_sum, 2)  # partial DSR-only subtotal clearly flagged in UI/PDF
        within_budget = None
    elif om_missing:
        overall_lc_status = f"Capital Only — O&M TBD ({len(om_missing)} active item(s) missing O&M/replacement)"
        overall_lc = None
        overall_cap = round(cap_sum, 2)
        within_budget = None if budget_cap_inr is None else overall_cap <= budget_cap_inr
    else:
        overall_lc_status = "5-Yr Lifecycle Complete (DSR Capital × Cost Index + User O&M/Replacement)"
        overall_cap = round(cap_sum, 2)
        overall_lc = round(cap_sum + om_sum + rep_sum, 2)
        within_budget = None if budget_cap_inr is None else overall_cap <= budget_cap_inr

    return work, {
        "cost_index": ci,
        "budget_cap_inr": budget_cap_inr,
        "active_items": active_items,
        "capital_total_inr": overall_cap,
        "om_5yr_total_inr": round(om_sum, 2) if (active_items > 0 and not om_missing and not unquoted_nonzero) else None,
        "replacement_5yr_total_inr": round(rep_sum, 2) if (active_items > 0 and not om_missing and not unquoted_nonzero) else None,
        "lifecycle_5yr_inr": overall_lc,
        "lifecycle_status": overall_lc_status,
        "within_budget": within_budget,
        "unquoted_nonzero_items": unquoted_nonzero,
        "vetoed_selected_items": vetoed_selected,
        "om_missing_items": om_missing,
    }


def load_official_refs(path: Path = SOURCED_DIR / "official_references_verified.csv") -> pd.DataFrame:
    """Load official gov.in PDF links, Delhi BCI circulars, and published warranty/service-life refs."""
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, dtype=str).fillna("")


def load_literature_constants(path: Path = SOURCED_DIR / "literature_constants.csv") -> pd.DataFrame:
    return pd.read_csv(path, dtype=str).fillna("")


def _clean_text(val: Any) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    s = str(val).strip()
    return "" if s.lower() in {"nan", "none", "null"} else s


def validate_observed_df(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str], list[str], int]:
    """Validate an uploaded or loaded speed-trap DataFrame without dropping outliers silently."""
    errors: list[str] = []
    warnings: list[str] = []
    if df is None or len(df.columns) == 0:
        return pd.DataFrame(columns=OBSERVED_EXPORT_COLS), ["CSV file has no columns."], warnings, 0

    work = df.copy()
    work.columns = [str(c).strip() for c in work.columns]
    missing_cols = [c for c in REQUIRED_OBSERVED_COLS if c not in work.columns]
    if missing_cols:
        errors.append(
            "Missing required column(s): " + ", ".join(missing_cols)
        )
        return pd.DataFrame(columns=OBSERVED_EXPORT_COLS), errors, warnings, 0

    if len(work) == 0:
        errors.append("CSV contains headers only (0 observed rows).")
        return pd.DataFrame(columns=OBSERVED_EXPORT_COLS), errors, warnings, 0

    valid_rows: list[dict[str, Any]] = []
    flagged_count = 0

    for idx, row in work.iterrows():
        row_num = idx + 2  # 1-based + header line
        row_errs: list[str] = []

        stretch = str(row.get("stretch_name", "")).strip()
        road_class = str(row.get("road_class", "")).strip().upper()
        zone = str(row.get("zone", "")).strip()
        direction = str(row.get("direction", "")).strip()
        vclass = str(row.get("vehicle_class", "")).strip()
        light_weather = str(row.get("light_weather", "")).strip()
        vantage = str(row.get("vantage", "")).strip()

        if not stretch:
            row_errs.append("blank stretch_name")
        if road_class not in ROAD_CLASSES:
            row_errs.append(f"invalid road_class '{road_class}'")
        if zone not in ZONES:
            row_errs.append(f"invalid zone '{zone}'")
        if direction not in DIRECTIONS:
            row_errs.append(f"invalid direction '{direction}'")
        if vclass not in VEHICLE_CLASSES:
            row_errs.append(f"invalid vehicle_class '{vclass}'")
        if light_weather not in LIGHT_WEATHER_OPTIONS:
            row_errs.append(f"invalid light_weather '{light_weather}'")
        if vantage not in VANTAGES:
            row_errs.append(f"invalid vantage '{vantage}'")

        d = _safe_float(row.get("trap_length_m"))
        dt = _safe_float(row.get("delta_t_s"))
        if d is None or d <= 0:
            row_errs.append("trap_length_m must be numeric > 0")
        if dt is None or dt <= 0:
            row_errs.append("delta_t_s must be numeric > 0")

        if row_errs:
            errors.append(f"Row {row_num}: " + "; ".join(row_errs))
            continue

        assert d is not None and dt is not None
        calc = compute_trap_speed(d, dt)
        is_flagged = bool(calc["outlier_flag"] or calc["trap_too_short"] or calc["high_uncertainty_dt"])
        if calc["outlier_flag"]:
            warnings.append(
                f"Row {row_num}: speed {calc['speed_kmh']:.1f} km/h outside plausible "
                f"[{OUTLIER_LOW_KMH:.0f}, {OUTLIER_HIGH_KMH:.0f}] km/h — retained for review, NOT deleted."
            )
        if calc["trap_too_short"]:
            warnings.append(f"Row {row_num}: {calc['trap_warning']}")
        if is_flagged:
            flagged_count += 1

        rec_id = _clean_text(row.get("record_id")) or f"OBS-{len(valid_rows) + 1:03d}"
        ts = _clean_text(row.get("timestamp_iso")) if "timestamp_iso" in work.columns else ""
        gps = _clean_text(row.get("chainage_or_gps")) if "chainage_or_gps" in work.columns else ""
        media = _clean_text(row.get("video_or_photo_ref")) if "video_or_photo_ref" in work.columns else ""
        notes = _clean_text(row.get("notes")) if "notes" in work.columns else ""

        valid_rows.append(
            {
                "record_id": rec_id,
                "run_id": _clean_text(row.get("run_id")),
                "timestamp_iso": ts,
                "stretch_name": stretch,
                "road_class": road_class,
                "chainage_or_gps": gps,
                "zone": zone,
                "direction": direction,
                "vehicle_class": vclass,
                "trap_length_m": d,
                "delta_t_s": dt,
                "speed_kmh": calc["speed_kmh"],
                "v_low_kmh": calc["v_low_kmh"],
                "v_high_kmh": calc["v_high_kmh"],
                "error_pct": calc["error_pct"],
                "light_weather": light_weather,
                "vantage": vantage,
                "video_or_photo_ref": media,
                "notes": notes,
                "provenance": "OBSERVED",
                "trap_too_short_flag": calc["trap_too_short"],
                "high_uncertainty_dt_flag": calc["high_uncertainty_dt"],
                "weather_uncertainty_flag": light_weather in {"Night/Glare", "Rain/Wet", "Fog"},
                "outlier_flag": calc["outlier_flag"],
            }
        )

    cleaned = pd.DataFrame(valid_rows)
    if not cleaned.empty:
        if (cleaned["video_or_photo_ref"] == "").any():
            missing_ref = int((cleaned["video_or_photo_ref"] == "").sum())
            warnings.append(
                f"{missing_ref} row(s) missing video_or_photo_ref — add clip/photo references for full auditability."
            )
        if (cleaned["timestamp_iso"] == "").any():
            warnings.append("Some rows lack timestamp_iso; add survey date/time for audit traceability.")
        if (cleaned["chainage_or_gps"] == "").any():
            warnings.append("Some rows lack chainage_or_gps; add location tags before final submission.")

    return cleaned, errors, warnings, flagged_count


def compute_speed_diagnostics(
    df: pd.DataFrame,
    direction_filter: str | None = None,
    class_filter: list[str] | None = None,
) -> dict[str, Any]:
    """Compute zone-level V85/V50, Lamm consistency, Gateway Decay, and Inter-Class Gap."""
    empty_zone = pd.DataFrame(
        columns=[
            "zone", "zone_order", "n", "v50", "v85", "v_mean", "v_min", "v_max",
            "night_pct", "wet_pct", "fog_pct", "mean_err_pct", "low_sample_flag",
        ]
    )
    if df is None or df.empty:
        return {
            "has_data": False,
            "filtered_df": pd.DataFrame(),
            "zone_summary": empty_zone,
            "lamm_transitions": [],
            "gateway_decay": {"available": False, "status_message": "No observed records loaded."},
            "inter_class_gap": {"available": False, "status_message": "INSUFFICIENT DATA — log both classes"},
            "honesty_warnings": [],
            "weather_split": {},
            "overall_n": 0,
            "overall_v85": None,
            "overall_v50": None,
            "overall_vmean": None,
            "mean_err_pct": None,
        }

    work = df.copy()
    if direction_filter and direction_filter != "All":
        work = work[work["direction"] == direction_filter]
    if class_filter:
        work = work[work["vehicle_class"].isin(class_filter)]

    if work.empty:
        return {
            "has_data": False,
            "filtered_df": work,
            "zone_summary": empty_zone,
            "lamm_transitions": [],
            "gateway_decay": {"available": False, "status_message": "No rows match selected filters."},
            "inter_class_gap": {"available": False, "status_message": "INSUFFICIENT DATA — log both classes"},
            "honesty_warnings": ["No observations match the active direction / vehicle-class filter."],
            "weather_split": {},
            "overall_n": 0,
            "overall_v85": None,
            "overall_v50": None,
            "overall_vmean": None,
            "mean_err_pct": None,
        }

    # Ensure derived speed columns exist even if caller passed minimal test dataframe.
    if "speed_kmh" not in work.columns:
        calcs = [compute_trap_speed(r["trap_length_m"], r["delta_t_s"]) for _, r in work.iterrows()]
        work["speed_kmh"] = [c["speed_kmh"] for c in calcs]
        work["error_pct"] = [c["error_pct"] for c in calcs]
        work["trap_too_short_flag"] = [c["trap_too_short"] for c in calcs]
        work["outlier_flag"] = [c["outlier_flag"] for c in calcs]

    rows: list[dict[str, Any]] = []
    for order_idx, z in enumerate(ZONES):
        sub = work[work["zone"] == z]
        if sub.empty:
            continue
        speeds = sub["speed_kmh"].astype(float).to_numpy()
        n = len(speeds)
        errs = pd.to_numeric(sub.get("error_pct"), errors="coerce").dropna()
        rows.append(
            {
                "zone": z,
                "zone_order": order_idx,
                "n": n,
                "v50": round(float(np.percentile(speeds, 50)), 2),
                "v85": round(float(np.percentile(speeds, 85)), 2),
                "v_mean": round(float(np.mean(speeds)), 2),
                "v_min": round(float(np.min(speeds)), 2),
                "v_max": round(float(np.max(speeds)), 2),
                "night_pct": round(float((sub["light_weather"] == "Night/Glare").mean() * 100.0), 1),
                "wet_pct": round(float((sub["light_weather"] == "Rain/Wet").mean() * 100.0), 1),
                "fog_pct": round(float((sub["light_weather"] == "Fog").mean() * 100.0), 1),
                "mean_err_pct": round(float(errs.mean()), 2) if not errs.empty else None,
                "low_sample_flag": n < MIN_RECOMMENDED_N,
            }
        )
    zone_summary = pd.DataFrame(rows)

    # Lamm's consistency across consecutive observed zones.
    lamm_transitions: list[dict[str, Any]] = []
    for i in range(len(zone_summary) - 1):
        r1 = zone_summary.iloc[i]
        r2 = zone_summary.iloc[i + 1]
        dv = float(r2["v85"] - r1["v85"])
        abs_dv = abs(dv)
        if abs_dv <= LAMM_GOOD_MAX:
            rating = "Good"
        elif abs_dv <= LAMM_FAIR_MAX:
            rating = "Fair"
        else:
            rating = "Poor"
        lamm_transitions.append(
            {
                "from_zone": str(r1["zone"]),
                "to_zone": str(r2["zone"]),
                "from_v85": float(r1["v85"]),
                "to_v85": float(r2["v85"]),
                "delta_v85": round(dv, 2),
                "abs_delta_v85": round(abs_dv, 2),
                "rating": rating,
            }
        )

    # Gateway Decay: V85,Core - V85,Gateway (flag rebound > 10 km/h).
    z_map = {str(r["zone"]): float(r["v85"]) for _, r in zone_summary.iterrows()}
    if "Gateway" in z_map and "Settlement Core" in z_map:
        rebound = z_map["Settlement Core"] - z_map["Gateway"]
        gateway_decay = {
            "available": True,
            "gateway_v85": round(z_map["Gateway"], 2),
            "core_v85": round(z_map["Settlement Core"], 2),
            "rebound_kmh": round(rebound, 2),
            "rebound_flag": rebound > GATEWAY_REBOUND_THRESHOLD,
            "status_message": (
                f"Mid-village rebound detected (+{rebound:.1f} km/h > {GATEWAY_REBOUND_THRESHOLD:.0f} km/h threshold)"
                if rebound > GATEWAY_REBOUND_THRESHOLD
                else f"No excessive rebound ({rebound:+.1f} km/h ≤ {GATEWAY_REBOUND_THRESHOLD:.0f} km/h)"
            ),
        }
    else:
        gateway_decay = {
            "available": False,
            "status_message": "INSUFFICIENT ZONES — observe both Gateway and Settlement Core.",
        }

    # Inter-Class Speed Gap: V85,Car - V50,2W/Agri.
    car_df = work[work["vehicle_class"] == "Car/SUV"]
    vuln_df = work[work["vehicle_class"].isin(["2W", "Agri/3W/Cycle"])]
    if not car_df.empty and not vuln_df.empty:
        car_v85 = float(np.percentile(car_df["speed_kmh"].astype(float), 85))
        vuln_v50 = float(np.percentile(vuln_df["speed_kmh"].astype(float), 50))
        gap = car_v85 - vuln_v50
        inter_class_gap = {
            "available": True,
            "car_v85": round(car_v85, 2),
            "vulnerable_v50": round(vuln_v50, 2),
            "gap_kmh": round(gap, 2),
            "n_car": int(len(car_df)),
            "n_vulnerable": int(len(vuln_df)),
            "status_message": f"Car V85 ({car_v85:.1f}) − 2W/Agri V50 ({vuln_v50:.1f}) = {gap:+.1f} km/h",
        }
    else:
        inter_class_gap = {
            "available": False,
            "car_v85": None,
            "vulnerable_v50": None,
            "gap_kmh": None,
            "n_car": int(len(car_df)),
            "n_vulnerable": int(len(vuln_df)),
            "status_message": "INSUFFICIENT DATA — log both classes",
        }

    # Honesty warnings.
    honesty_warnings: list[str] = []
    low_zones = zone_summary[zone_summary["low_sample_flag"]]
    if not low_zones.empty:
        zlist = ", ".join(f"{r['zone']} (n={int(r['n'])})" for _, r in low_zones.iterrows())
        honesty_warnings.append(
            f"Low sample size (< {MIN_RECOMMENDED_N}) in zone(s): {zlist}. "
            "Do NOT extrapolate these figures into district-wide claims."
        )
    weather_split = {k: int(v) for k, v in work["light_weather"].value_counts().items()}
    night_share = (work["light_weather"] == "Night/Glare").mean() * 100.0
    if night_share > 25.0:
        honesty_warnings.append(
            f"Night/Glare accounts for {night_share:.1f}% of observations (> 25%); "
            "manual timing error is likely wider than ±0.2 s due to glare and low contrast."
        )
    if (work["light_weather"].isin(["Rain/Wet", "Fog"])).any():
        wet_n = int((work["light_weather"] == "Rain/Wet").sum())
        fog_n = int((work["light_weather"] == "Fog").sum())
        honesty_warnings.append(
            f"Adverse conditions included (Rain/Wet: {wet_n}, Fog: {fog_n}) — treat as elevated-uncertainty records."
        )
    if len(zone_summary) == 1:
        honesty_warnings.append(
            "Only 1 corridor zone observed — cross-zone Lamm |ΔV85| and Gateway Decay are skipped."
        )
    if "trap_too_short_flag" in work.columns and work["trap_too_short_flag"].any():
        cnt = int(work["trap_too_short_flag"].sum())
        honesty_warnings.append(
            f"{cnt} observation(s) exceeded 70 km/h on a <50 m trap; widen trap to 50 m+ in repeat surveys."
        )
    if "outlier_flag" in work.columns and work["outlier_flag"].any():
        cnt = int(work["outlier_flag"].sum())
        honesty_warnings.append(
            f"{cnt} speed outlier(s) (<2 or >180 km/h) retained for audit review."
        )

    all_speeds = work["speed_kmh"].astype(float).to_numpy()
    all_errs = pd.to_numeric(work.get("error_pct"), errors="coerce").dropna()
    return {
        "has_data": True,
        "filtered_df": work,
        "zone_summary": zone_summary,
        "lamm_transitions": lamm_transitions,
        "gateway_decay": gateway_decay,
        "inter_class_gap": inter_class_gap,
        "honesty_warnings": honesty_warnings,
        "weather_split": weather_split,
        "overall_n": int(len(work)),
        "overall_v85": round(float(np.percentile(all_speeds, 85)), 2),
        "overall_v50": round(float(np.percentile(all_speeds, 50)), 2),
        "overall_vmean": round(float(np.mean(all_speeds)), 2),
        "mean_err_pct": round(float(all_errs.mean()), 2) if not all_errs.empty else None,
    }


def screen_treatments(treatments_df: pd.DataFrame, context: dict[str, Any]) -> pd.DataFrame:
    """Apply deterministic IRC:99-2018 Red-Card eligibility screening over T1–T9."""
    road_class = str(context.get("road_class", "NH")).upper()
    hgv_pct = _safe_float(context.get("hgv_pct"))
    approach_v85 = context.get("approach_v85")
    lighting_present = context.get("lighting_present")
    cross_drainage_ok = context.get("cross_drainage_ok")
    unpaved_shoulder_bypass = context.get("unpaved_shoulder_bypass")
    surface_wet_monsoon = context.get("surface_wet_monsoon")
    school_ped_demand = str(context.get("school_ped_demand", "Moderate"))
    approach_on_curve = context.get("approach_on_curve")
    carriageway_ok_7m = context.get("carriageway_width_ok_7m")
    grid_power_available = context.get("grid_power_available")
    speed_source_mode = str(context.get("speed_source_mode", "NO_SPEED_DATA"))

    v85_val = float(approach_v85) if approach_v85 is not None else None
    results: list[dict[str, Any]] = []

    site_fields = ("hgv_pct", "lighting_present", "cross_drainage_ok", "unpaved_shoulder_bypass",
                   "surface_wet_monsoon", "school_ped_demand", "approach_on_curve",
                   "carriageway_width_ok_7m", "grid_power_available")
    pending_site = any(k in context and context[k] is None for k in site_fields)

    for _, row in treatments_df.iterrows():
        tid = str(row["treatment_id"]).strip()
        disallowed = [x.strip().upper() for x in str(row.get("disallowed_road_classes", "")).split(";") if x.strip()]
        prereqs = [x.strip() for x in str(row.get("prerequisite_ids", "")).split(";") if x.strip()]
        requires_lighting = _parse_bool(row.get("requires_lighting"))
        requires_drainage = _parse_bool(row.get("requires_drainage"))
        bypass_sensitive = _parse_bool(row.get("shoulder_bypass_sensitive"))
        wet_risk = str(row.get("wet_skid_risk", "")).strip()

        veto_reasons: list[str] = []
        cond_reasons: list[str] = []

        if tid == "T1":  # Conventional Speed Hump (circular)
            if road_class in disallowed:
                veto_reasons.append(f"Road class {road_class} disallows circular speed humps.")
            if hgv_pct is not None and hgv_pct > 15.0:
                veto_reasons.append(f"HGV/bus share ({hgv_pct:.0f}%) exceeds 15% threshold.")
            if v85_val is not None and v85_val > 60.0:
                veto_reasons.append(f"Approach V85 ({v85_val:.1f} km/h) exceeds 60 km/h safe abrupt-hump threshold.")
            if cross_drainage_ok is False:
                veto_reasons.append("Cross-drainage inadequate — circular hump risks ponding/flood hazard.")
            if lighting_present is False:
                cond_reasons.append("Bundle lighting (T9) + advance warning assembly (T5) before installation.")
            if unpaved_shoulder_bypass:
                cond_reasons.append("Shoulder bypass risk — add edge curbing/hardened shoulders.")
            if school_ped_demand == "High":
                cond_reasons.append("Prefer flat-top speed table (T3) at pedestrian crossings instead of circular hump.")

        elif tid == "T2":  # Unlit Chicane / Horizontal Deflection
            if lighting_present is False:
                veto_reasons.append("Unlit corridor — unlit horizontal deflection is a night fixed-object crash trap.")
            if road_class in disallowed:
                veto_reasons.append(f"Road class {road_class} disallows unlit/abrupt chicanes.")
            if hgv_pct is not None and hgv_pct >= 15.0:
                veto_reasons.append(f"HGV/bus share ({hgv_pct:.0f}%) ≥ 15% — swept-path / trailer off-tracking failure.")
            if cross_drainage_ok is False:
                veto_reasons.append("Cross-drainage inadequate — curb build-outs will impound runoff.")
            if unpaved_shoulder_bypass:
                cond_reasons.append("Hardened shoulder/edge curbing needed to prevent off-road bypass.")
            if v85_val is not None and v85_val > 65.0:
                cond_reasons.append(f"High approach V85 ({v85_val:.1f} km/h) — precede with staged TBM (T4) & gateway signs (T5).")

        elif tid == "T3":  # Flat-Top Speed Table / Raised Pedestrian Crossing
            if road_class == "NH" and (v85_val is None or v85_val > 65.0):
                veto_reasons.append(
                    "High-speed NH corridor (V85 > 65 km/h or unverified) — do not place uncontrolled raised table without gateway reduction."
                )
            if road_class in ("NH", "SH") and hgv_pct is not None and hgv_pct >= 25.0:
                veto_reasons.append(f"Heavy HGV/bus share ({hgv_pct:.0f}% ≥ 25%) on {road_class} corridor.")
            if cross_drainage_ok is False:
                cond_reasons.append("Must retrofit side-drain/scupper cross-drainage before building raised table.")
            if lighting_present is False:
                cond_reasons.append("Must bundle junction lighting (T9) + retroreflective warning signs (T5).")
            if road_class == "SH" and hgv_pct is not None and 15.0 <= hgv_pct < 25.0:
                cond_reasons.append("Verify ramp slope (HGV/bus comfort) & pair with advance T4/T5 warnings.")
            if unpaved_shoulder_bypass:
                cond_reasons.append("Add edge curbing/bollard verge control to stop shoulder bypass.")
            if school_ped_demand == "Low":
                cond_reasons.append("Low crossing demand — confirm pedestrian desire line before vertical construction.")

        elif tid == "T4":  # Staged Transverse Bar Markings (TBM)
            if surface_wet_monsoon:
                cond_reasons.append("Monsoon/wet corridor — specify anti-skid high-friction thermoplastic & glass beads for 2W braking safety.")
            if approach_on_curve:
                cond_reasons.append("Keep bars on straight approach tangent upstream of curve entry; avoid slick apex bars.")

        elif tid == "T5":  # Retroreflective Gateway Sign Assembly (IRC:67)
            pass  # Baseline mandatory assembly — always eligible.

        elif tid == "T6":  # Solar Road Studs / Flashing Warning Blinkers
            if surface_wet_monsoon:
                cond_reasons.append("Specify IP68 waterproofing and battery autonomy for prolonged monsoon cloud cover.")
            if road_class in ("NH", "SH"):
                cond_reasons.append("Specify heavy HGV crush-load rating for carriageway studs.")

        elif tid == "T7":  # Approach Rumble Strips (tangent-only)
            if approach_on_curve:
                veto_reasons.append("Tangent-only rule violated — do NOT place rumble strips inside horizontal curves (2W braking instability).")
            if road_class == "PMGSY" and school_ped_demand == "High":
                cond_reasons.append("Adjacent to village school/homes — assess acoustic nuisance; prefer visual TBM (T4) + raised crossing (T3).")
            if surface_wet_monsoon:
                cond_reasons.append("Wet-skid warning for 2W riders — maintain shallow IRC-compliant profile & drainage slots.")
            if unpaved_shoulder_bypass:
                cond_reasons.append("Monitor shoulder-bypass rutting by 2W riders avoiding rumble strips.")

        elif tid == "T8":  # Pedestrian Refuge Island
            if carriageway_ok_7m is False:
                veto_reasons.append("Carriageway < 7.0 m — insufficient lane width clearance for central refuge island.")
            if lighting_present is False:
                cond_reasons.append("Must bundle junction lighting (T9) + keep-left retroreflective bollards/studs (T5/T6).")
            if cross_drainage_ok is False:
                cond_reasons.append("Ensure runoff does not pond around island noses during monsoon.")
            if v85_val is not None and v85_val > 70.0:
                cond_reasons.append("High approach V85 (> 70 km/h) — precede with T4 staged TBM & T5 speed-limit step-down.")

        elif tid == "T9":  # Junction Lighting & Thermoplastic Shoulder Delineation
            if grid_power_available is False:
                cond_reasons.append("Grid power absent/unreliable — specify solar LED poles with battery backup + passive edge lines.")
            if surface_wet_monsoon:
                cond_reasons.append("Specify wet-night retroreflective glass beads on thermoplastic edge lines.")

        if v85_val is None and tid in {"T1", "T2", "T3", "T8"}:
            cond_reasons.append("Approach speed must be checked before using this treatment.")
        if pending_site:
            cond_reasons.append("Complete the missing site checks before deciding suitability.")
        if veto_reasons:
            status = "RED CARD"
            reason_text = " ".join(veto_reasons)
        elif cond_reasons:
            status = "CONDITIONAL"
            reason_text = " ".join(cond_reasons)
        else:
            status = "ELIGIBLE"
            reason_text = "Passes configured IRC:99-2018 / IRC:67 / IRC:35 screening gates for current corridor context."

        # Environment note (wet-skid / drainage / shoulder-bypass).
        env_bits = [f"Wet-skid risk: {wet_risk or 'See IRC PDF'}"]
        if requires_drainage:
            env_bits.append("Cross-drainage: Unknown" if cross_drainage_ok is None else "Cross-drainage: OK" if cross_drainage_ok else "Cross-drainage: DEFICIENT")
        if bypass_sensitive:
            env_bits.append("Shoulder-bypass risk: Unknown" if unpaved_shoulder_bypass is None else "Shoulder-bypass risk: HIGH" if unpaved_shoulder_bypass else "Shoulder-bypass risk: Controlled")
        if requires_lighting:
            env_bits.append("Lighting: Unknown" if lighting_present is None else "Lighting: Present" if lighting_present else "Lighting: MISSING (bundle T9)")

        # Active prerequisites (dynamic T9 bundling for physical devices if corridor is unlit).
        dyn_prereqs = list(prereqs)
        if requires_lighting and lighting_present is False and "T9" not in dyn_prereqs:
            dyn_prereqs.append("T9")

        results.append(
            {
                "treatment_id": tid,
                "name": str(row["name"]),
                "category": str(row["category"]),
                "irc_ref": str(row["irc_ref"]),
                "clause_note": str(row["clause_note"]),
                "status": status,
                "triggered_rules": "; ".join(veto_reasons if veto_reasons else cond_reasons) or "None",
                "safety_reason": reason_text,
                "compliant_alternative": str(row["compliant_alternative"]),
                "env_note": " | ".join(env_bits),
                "prerequisite_ids": ";".join(dyn_prereqs),
                "maintenance_note": str(row["maintenance_note"]),
                "priority_tier": int(_safe_float(row.get("priority_tier")) or 1),
                "speed_source_mode": speed_source_mode,
            }
        )

    return pd.DataFrame(results)


def validate_sor_rates(sor_df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Verify which SoR rows have real, cited, verified rates (never accept blank/unverified prices)."""
    work = sor_df.copy()
    if work.empty:
        return work, {"total_rows": 0, "verified_rows": 0, "pending_rows": 0, "warnings": ["Empty SoR table."]}

    row_verified_flags: list[bool] = []
    status_labels: list[str] = []
    warnings: list[str] = []

    for _, row in work.iterrows():
        tid = str(row.get("treatment_id", "")).strip()
        cap = _safe_float(row.get("capital_inr"))
        om = _safe_float(row.get("annual_om_inr"))
        rep_yr = _safe_float(row.get("replacement_years"))
        rep_inr = _safe_float(row.get("replacement_inr"))
        flag = _parse_bool(row.get("verified_flag"))
        doc = str(row.get("source_doc", "")).strip()
        page = str(row.get("source_page_or_item", "")).strip()
        eff_date = str(row.get("effective_date", "")).strip()
        if doc.lower() == "nan":
            doc = ""
        if page.lower() == "nan":
            page = ""
        if eff_date.lower() == "nan":
            eff_date = ""

        numeric_ok = cap is not None and cap >= 0 and om is not None and om >= 0
        rep_ok = True
        if rep_yr is not None and rep_yr <= 0:
            rep_ok = False
        if rep_inr is not None and rep_inr < 0:
            rep_ok = False
        if rep_yr is not None and 0 < rep_yr <= 5 and rep_inr is None:
            warnings.append(f"{tid}: replacement_years={rep_yr:g} ≤ 5 but replacement_inr is blank.")
            rep_ok = False

        if flag and (not numeric_ok or not doc or not rep_ok):
            warnings.append(
                f"{tid}: marked verified_flag=true, but missing valid capital/O&M/replacement cost or official source_doc — held as PENDING_VERIFICATION."
            )
            verified = False
        elif flag and numeric_ok and doc and rep_ok:
            verified = True
            if not page or not eff_date:
                warnings.append(
                    f"{tid}: verified with source_doc, but source_page_or_item or effective_date is blank — add before final submission."
                )
        else:
            verified = False

        row_verified_flags.append(verified)
        status_labels.append("VERIFIED" if verified else "PENDING_VERIFICATION")

    work["row_verified"] = row_verified_flags
    work["source_status"] = status_labels
    verified_count = int(sum(row_verified_flags))
    return work, {
        "total_rows": len(work),
        "verified_rows": verified_count,
        "pending_rows": len(work) - verified_count,
        "warnings": warnings,
    }


def compute_lifecycle_cost(
    capital_inr: float,
    annual_om_inr: float,
    replacement_years: float | None = None,
    replacement_inr: float | None = None,
    horizon_years: int = 5,
) -> dict[str, Any]:
    """Compute 5-year lifecycle cost: Capital + 5 × Annual O&M + Replacement (if cycle ≤ 5)."""
    cap = float(capital_inr)
    om = float(annual_om_inr)
    if cap < 0 or om < 0:
        raise ValueError("Capital and annual O&M costs must be non-negative.")

    rep_yr = float(replacement_years) if replacement_years is not None and math.isfinite(float(replacement_years)) else None
    rep_amt = float(replacement_inr) if replacement_inr is not None and math.isfinite(float(replacement_inr)) else 0.0
    if rep_amt < 0:
        raise ValueError("Replacement cost must be non-negative.")

    replacement_applied = rep_yr is not None and 0 < rep_yr <= horizon_years
    rep_total = rep_amt if replacement_applied else 0.0
    om_total = horizon_years * om
    lifecycle_total = cap + om_total + rep_total
    short_cycle_note = ""
    if replacement_applied and rep_yr is not None and rep_yr < horizon_years / 2.0:
        short_cycle_note = (
            f"Note: replacement cycle ({rep_yr:g} yr) occurs multiple times in {horizon_years} yr; "
            "formula counts 1 cycle per spec — adjust manually if tendering multi-cycle upkeep."
        )
    return {
        "capital_inr": round(cap, 2),
        "om_total_inr": round(om_total, 2),
        "replacement_cost_inr": round(rep_total, 2),
        "replacement_applied": replacement_applied,
        "lifecycle_total_inr": round(lifecycle_total, 2),
        "short_cycle_note": short_cycle_note,
    }


def _expand_with_prereqs(
    seed_ids: list[str],
    status_map: dict[str, str],
    prereq_map: dict[str, list[str]],
) -> tuple[list[str], list[str]]:
    """Expand non-vetoed treatment IDs with eligible/conditional prerequisites."""
    included: list[str] = []
    blocked_notes: list[str] = []

    def can_include(tid: str, visiting: set[str]) -> bool:
        if tid in included:
            return True
        if tid in visiting or status_map.get(tid) == "RED CARD" or tid not in status_map:
            return False
        visiting.add(tid)
        for p in prereq_map.get(tid, []):
            if status_map.get(p) == "RED CARD":
                blocked_notes.append(f"{tid} skipped because prerequisite {p} is RED CARD.")
                visiting.remove(tid)
                return False
            if not can_include(p, visiting):
                blocked_notes.append(f"{tid} skipped because prerequisite {p} could not be bundled.")
                visiting.remove(tid)
                return False
        visiting.remove(tid)
        if tid not in included:
            included.append(tid)
        return True

    for sid in seed_ids:
        if status_map.get(sid) == "RED CARD":
            continue
        can_include(sid, set())
    return included, blocked_notes


def optimize_packages(
    screened_df: pd.DataFrame,
    validated_sor_df: pd.DataFrame,
    budget_cap_inr: float | None,
    has_observed_speeds: bool = False,
) -> dict[str, Any]:
    """Generate Minimum Viable, Balanced, and Comprehensive packages with strict SoR verification gate."""
    status_map = {str(r["treatment_id"]): str(r["status"]) for _, r in screened_df.iterrows()}
    name_map = {str(r["treatment_id"]): str(r["name"]) for _, r in screened_df.iterrows()}
    tier_map = {str(r["treatment_id"]): int(r["priority_tier"]) for _, r in screened_df.iterrows()}
    prereq_map = {
        str(r["treatment_id"]): [x.strip() for x in str(r["prerequisite_ids"]).split(";") if x.strip()]
        for _, r in screened_df.iterrows()
    }
    sor_map = {str(r["treatment_id"]).strip(): r for _, r in validated_sor_df.iterrows()}

    non_vetoed = [tid for tid, st in status_map.items() if st != "RED CARD"]
    vetoed = [tid for tid, st in status_map.items() if st == "RED CARD"]

    # Deterministic tiered candidates (never include RED CARD items).
    tier_seeds = {
        "Minimum Viable": [t for t in ("T5", "T6", "T4") if t in non_vetoed],
        "Balanced": [t for t in ("T5", "T6", "T4", "T9", "T3", "T7") if t in non_vetoed],
        "Comprehensive": list(non_vetoed),
    }

    packages: list[dict[str, Any]] = []
    for pkg_name, seeds in tier_seeds.items():
        ids, blocked_notes = _expand_with_prereqs(seeds, status_map, prereq_map)
        priced_ids = [tid for tid in ids if tid in sor_map and bool(sor_map[tid].get("row_verified", False))]
        unpriced_ids = [tid for tid in ids if tid not in priced_ids]

        # Strict honesty gate: refuse final tender total when ANY selected row is unverified.
        if len(ids) == 0:
            packages.append(
                {
                    "package": pkg_name,
                    "treatment_ids": [],
                    "treatment_names": [],
                    "pricing_complete": False,
                    "priced_count": 0,
                    "total_count": 0,
                    "unpriced_ids": [],
                    "capital_total_inr": None,
                    "om_5yr_total_inr": None,
                    "replacement_5yr_total_inr": None,
                    "lifecycle_5yr_inr": None,
                    "within_budget": None,
                    "priority_score": 0,
                    "priority_per_lakh": None,
                    "covered_items": [],
                    "unresolved_items": [f"{t} (RED CARD — vetoed)" for t in vetoed] + blocked_notes,
                    "status_message": "No non-vetoed treatments in this tier under current site context.",
                }
            )
            continue

        if unpriced_ids:
            packages.append(
                {
                    "package": pkg_name,
                    "treatment_ids": ids,
                    "treatment_names": [name_map[t] for t in ids],
                    "pricing_complete": False,
                    "priced_count": len(priced_ids),
                    "total_count": len(ids),
                    "unpriced_ids": unpriced_ids,
                    "capital_total_inr": None,
                    "om_5yr_total_inr": None,
                    "replacement_5yr_total_inr": None,
                    "lifecycle_5yr_inr": None,
                    "within_budget": None,
                    "priority_score": sum(tier_map[t] for t in ids),
                    "priority_per_lakh": None,
                    "covered_items": [f"{t}: {name_map[t]}" for t in ids],
                    "unresolved_items": (
                        [f"{t}: {name_map[t]} (not in package)" for t in non_vetoed if t not in ids]
                        + [f"{t}: {name_map[t]} (RED CARD — vetoed)" for t in vetoed]
                        + blocked_notes
                    ),
                    "status_message": (
                        f"{len(priced_ids)} of {len(ids)} treatments priced from verified SoR; "
                        "fill remaining rows to compute total."
                    ),
                }
            )
            continue

        # All selected treatments have verified SoR rates -> compute exact costs & enforce budget cap.
        def _pkg_costs(sel_ids: list[str]) -> tuple[float, float, float, float]:
            cap_sum = 0.0
            om_sum = 0.0
            rep_sum = 0.0
            lc_sum = 0.0
            for t in sel_ids:
                sr = sor_map[t]
                lc = compute_lifecycle_cost(
                    capital_inr=_safe_float(sr.get("capital_inr")) or 0.0,
                    annual_om_inr=_safe_float(sr.get("annual_om_inr")) or 0.0,
                    replacement_years=_safe_float(sr.get("replacement_years")),
                    replacement_inr=_safe_float(sr.get("replacement_inr")),
                )
                cap_sum += lc["capital_inr"]
                om_sum += lc["om_total_inr"]
                rep_sum += lc["replacement_cost_inr"]
                lc_sum += lc["lifecycle_total_inr"]
            return cap_sum, om_sum, rep_sum, lc_sum

        selected = list(ids)
        deferred_by_budget: list[str] = []
        cap_sum, om_sum, rep_sum, lc_sum = _pkg_costs(selected)

        # Respect budget cap by trimming lowest-priority non-prerequisite items first.
        while budget_cap_inr is not None and cap_sum > budget_cap_inr and selected:
            needed_prereqs = {
                p for t in selected for p in prereq_map.get(t, []) if p in selected
            }
            removable = [t for t in selected if t not in needed_prereqs]
            if not removable:
                break
            removable.sort(key=lambda t: (tier_map[t], -(_safe_float(sor_map[t].get("capital_inr")) or 0.0)))
            drop_t = removable[0]
            selected.remove(drop_t)
            deferred_by_budget.append(drop_t)
            cap_sum, om_sum, rep_sum, lc_sum = _pkg_costs(selected)

        within_budget = None if budget_cap_inr is None else cap_sum <= budget_cap_inr and len(selected) > 0
        priority_score = sum(tier_map[t] for t in selected)
        priority_per_lakh = (
            round(priority_score / (cap_sum / 100000.0), 2)
            if (has_observed_speeds and cap_sum > 0 and selected)
            else None
        )
        status_msg = (
            "No budget cap entered." if budget_cap_inr is None else
            f"Verified SoR total within {format_inr(budget_cap_inr)} cap."
            if within_budget
            else f"Lowest-cost valid bundle ({format_inr(cap_sum)}) exceeds {format_inr(budget_cap_inr)} cap."
        )
        if deferred_by_budget:
            status_msg += f" Deferred due to cap: {', '.join(deferred_by_budget)}."

        packages.append(
            {
                "package": pkg_name,
                "treatment_ids": selected,
                "treatment_names": [name_map[t] for t in selected],
                "pricing_complete": True,
                "priced_count": len(selected),
                "total_count": len(selected),
                "unpriced_ids": [],
                "capital_total_inr": round(cap_sum, 2),
                "om_5yr_total_inr": round(om_sum, 2),
                "replacement_5yr_total_inr": round(rep_sum, 2),
                "lifecycle_5yr_inr": round(lc_sum, 2),
                "within_budget": within_budget,
                "priority_score": priority_score,
                "priority_per_lakh": priority_per_lakh,
                "covered_items": [f"{t}: {name_map[t]}" for t in selected],
                "unresolved_items": (
                    [f"{t}: {name_map[t]} (deferred — budget cap)" for t in deferred_by_budget]
                    + [f"{t}: {name_map[t]} (not in tier)" for t in non_vetoed if t not in ids]
                    + [f"{t}: {name_map[t]} (RED CARD — vetoed)" for t in vetoed]
                    + blocked_notes
                ),
                "status_message": status_msg,
            }
        )

    return {
        "budget_cap_inr": budget_cap_inr,
        "packages": packages,
        "vetoed_ids": vetoed,
        "all_verified": all(p["pricing_complete"] for p in packages if p["total_count"] > 0),
    }


def estimate_nilsson_range(
    v_before_kmh: float,
    v_after_kmh: float,
    n_low: float = NILSSON_EXP_LOW,
    n_mid: float = NILSSON_EXP_ELVIK_RURAL,
    n_high: float = NILSSON_EXP_HIGH,
) -> dict[str, Any]:
    """Nilsson's Power Model: Fatalities_after / Fatalities_before ≈ (V_after / V_before)^n."""
    vb = float(v_before_kmh)
    va = float(v_after_kmh)
    if vb <= 0 or va <= 0:
        raise ValueError("Both V_before and V_after must be > 0 km/h.")
    ratio = va / vb
    r_low_exp = ratio ** n_low
    r_orig_exp = ratio ** NILSSON_EXP_ORIGINAL
    r_mid_exp = ratio ** n_mid
    r_high_exp = ratio ** n_high
    pct_values = [(r_low_exp - 1.0) * 100.0, (r_high_exp - 1.0) * 100.0]
    return {
        "v_before_kmh": round(vb, 2),
        "v_after_kmh": round(va, 2),
        "speed_ratio": round(ratio, 4),
        "speed_change_pct": round((ratio - 1.0) * 100.0, 2),
        "ratio_n_3_6": round(r_low_exp, 4),
        "ratio_n_4_0": round(r_orig_exp, 4),
        "ratio_n_4_1": round(r_mid_exp, 4),
        "ratio_n_4_5": round(r_high_exp, 4),
        "change_pct_min": round(min(pct_values), 1),
        "change_pct_max": round(max(pct_values), 1),
        "change_pct_elvik_4_1": round((r_mid_exp - 1.0) * 100.0, 1),
        "exponents": {"low": n_low, "original": NILSSON_EXP_ORIGINAL, "elvik_rural": n_mid, "high": n_high},
    }


def who_rosen_sander_fatality_prob(speed_kmh: float) -> float:
    """Rosén & Sander (2009) GIDAS logistic fatality curve: 1 / (1 + exp(6.9 - 0.090·v))."""
    v = float(speed_kmh)
    return 1.0 / (1.0 + math.exp(ROSEN_SANDER_A - ROSEN_SANDER_B * v))


def compare_two_observed(
    df_a: pd.DataFrame,
    df_b: pd.DataFrame,
    label_a: str = "Baseline / Stretch A",
    label_b: str = "Comparison / After",
) -> dict[str, Any]:
    """Compare two real OBSERVED CSVs for ΔV85, Δ|ΔV85|, Gateway Decay shift, and sample-size deltas."""
    diag_a = compute_speed_diagnostics(df_a)
    diag_b = compute_speed_diagnostics(df_b)
    if not diag_a["has_data"] or not diag_b["has_data"]:
        return {
            "available": False,
            "message": "Both Primary and Comparison OBSERVED datasets must contain valid rows.",
        }

    max_lamm_a = max((t["abs_delta_v85"] for t in diag_a["lamm_transitions"]), default=None)
    max_lamm_b = max((t["abs_delta_v85"] for t in diag_b["lamm_transitions"]), default=None)
    gw_a = diag_a["gateway_decay"]["rebound_kmh"] if diag_a["gateway_decay"]["available"] else None
    gw_b = diag_b["gateway_decay"]["rebound_kmh"] if diag_b["gateway_decay"]["available"] else None

    zone_compare_rows: list[dict[str, Any]] = []
    za = diag_a["zone_summary"].set_index("zone")
    zb = diag_b["zone_summary"].set_index("zone")
    for z in ZONES:
        if z in za.index or z in zb.index:
            va = float(za.loc[z, "v85"]) if z in za.index else None
            vb = float(zb.loc[z, "v85"]) if z in zb.index else None
            na = int(za.loc[z, "n"]) if z in za.index else 0
            nb = int(zb.loc[z, "n"]) if z in zb.index else 0
            zone_compare_rows.append(
                {
                    "zone": z,
                    f"{label_a} n": na,
                    f"{label_a} V85": va,
                    f"{label_b} n": nb,
                    f"{label_b} V85": vb,
                    "ΔV85 (B−A)": round(vb - va, 2) if (va is not None and vb is not None) else None,
                }
            )

    warnings: list[str] = []
    if diag_a["overall_n"] < MIN_RECOMMENDED_N or diag_b["overall_n"] < MIN_RECOMMENDED_N:
        warnings.append(
            f"Small sample caveat: {label_a} n={diag_a['overall_n']}, {label_b} n={diag_b['overall_n']} "
            f"(recommended ≥ {MIN_RECOMMENDED_N}). Treat deltas as exploratory."
        )

    return {
        "available": True,
        "label_a": label_a,
        "label_b": label_b,
        "n_a": diag_a["overall_n"],
        "n_b": diag_b["overall_n"],
        "delta_n": diag_b["overall_n"] - diag_a["overall_n"],
        "v85_a": diag_a["overall_v85"],
        "v85_b": diag_b["overall_v85"],
        "delta_v85": round(diag_b["overall_v85"] - diag_a["overall_v85"], 2),
        "max_abs_lamm_a": max_lamm_a,
        "max_abs_lamm_b": max_lamm_b,
        "delta_max_abs_lamm": (
            round(max_lamm_b - max_lamm_a, 2)
            if (max_lamm_a is not None and max_lamm_b is not None)
            else None
        ),
        "gateway_rebound_a": gw_a,
        "gateway_rebound_b": gw_b,
        "delta_gateway_rebound": (
            round(gw_b - gw_a, 2) if (gw_a is not None and gw_b is not None) else None
        ),
        "zone_compare_df": pd.DataFrame(zone_compare_rows),
        "warnings": warnings,
    }
