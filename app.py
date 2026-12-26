"""SPEEDWISE — Rural speed-transition audit, IRC:99 screening & DSR estimate."""

from __future__ import annotations

import html
import re
import time
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import engine
import report
import xlsx_export

st.set_page_config(
    page_title="SPEEDWISE | Rural Speed & IRC:99 Audit",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Drafting-sheet tokens: flat paper #FAFAF8, white tables, ink #111827, blueprint navy #0F223D, hairline rules #CBD5E1.
st.markdown(
    """
    <style>
    :root {
        --ink: #111827;
        --navy: #0F223D;
        --muted: #4B5563;
        --rule: #CBD5E1;
        --rule-dark: #0F223D;
        --paper: #FAFAF8;
        --green: #065F46;
        --green-bg: #ECFDF5;
        --amber: #92400E;
        --amber-bg: #FFFBEB;
        --red: #991B1B;
        --red-bg: #FEF2F2;
        --blue: #1E40AF;
        --blue-bg: #EFF6FF;
        --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }
    .stApp { background: var(--paper); color: var(--ink); }
    section[data-testid="stMain"] .block-container {
        padding: 1.1rem 1.6rem 2rem 1.6rem;
        max-width: 100%;
    }
    section[data-testid="stSidebar"] {
        border-right: 1px solid var(--rule);
    }
    /* Engineering drawing title block — flat, zero gradient, zero rounded box */
    .masthead {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: flex-end;
        gap: 0.75rem;
        border-bottom: 2px solid var(--rule-dark);
        padding-bottom: 0.65rem;
        margin-bottom: 0.9rem;
    }
    .masthead h1 {
        margin: 0;
        padding: 0;
        font-size: 1.55rem;
        font-weight: 800;
        letter-spacing: 0.04em;
        color: var(--navy);
        line-height: 1.1;
    }
    .masthead-sub {
        margin-top: 0.25rem;
        font-size: 0.84rem;
        color: var(--muted);
    }
    .masthead-meta {
        font-family: var(--mono);
        font-size: 0.75rem;
        color: var(--navy);
        text-align: right;
        line-height: 1.45;
        white-space: nowrap;
    }
    /* Hairline ledger strip for key figures */
    .ledger {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        border-top: 1px solid var(--rule-dark);
        border-bottom: 1px solid var(--rule);
        background: #FFFFFF;
        margin: 0.5rem 0 0.9rem 0;
    }
    .ledger-cell {
        padding: 0.55rem 0.75rem;
        border-right: 1px solid var(--rule);
    }
    .ledger-cell:last-child { border-right: none; }
    .ledger-lbl {
        font-size: 0.70rem;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--muted);
        font-weight: 600;
    }
    .ledger-val {
        font-family: var(--mono);
        font-size: 1.12rem;
        font-weight: 700;
        color: var(--ink);
        margin-top: 0.14rem;
        font-variant-numeric: tabular-nums;
    }
    .ledger-sub {
        font-size: 0.72rem;
        color: var(--muted);
        margin-top: 0.08rem;
    }
    .val-red { color: var(--red) !important; }
    .val-amber { color: var(--amber) !important; }
    .val-green { color: var(--green) !important; }
    /* Sharp rectangular technical tags */
    .tag {
        display: inline-block;
        padding: 0.08rem 0.38rem;
        border-radius: 2px;
        font-family: var(--mono);
        font-size: 0.67rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        vertical-align: middle;
        border: 1px solid transparent;
        white-space: nowrap;
        margin-right: 0.2rem;
    }
    .t-obs { background: var(--green-bg); color: var(--green); border-color: #A7F3D0; }
    .t-src { background: var(--blue-bg); color: var(--blue); border-color: #BFDBFE; }
    .t-der { background: #F1F5F9; color: var(--navy); border-color: var(--rule); }
    .t-red { background: var(--red-bg); color: var(--red); border-color: #FECACA; }
    .t-amb { background: var(--amber-bg); color: var(--amber); border-color: #FDE68A; }
    .t-ok  { background: var(--green-bg); color: var(--green); border-color: #A7F3D0; }
    /* Engineering specification tables */
    table.spec {
        width: 100%;
        border-collapse: collapse;
        background: #FFFFFF;
        border: 1px solid var(--rule);
        font-size: 0.80rem;
        margin: 0.45rem 0 0.9rem 0;
    }
    table.spec th {
        background: var(--navy);
        color: #FFFFFF;
        text-align: left;
        padding: 0.45rem 0.6rem;
        font-weight: 600;
        font-size: 0.75rem;
        letter-spacing: 0.02em;
        border-right: 1px solid rgba(255,255,255,0.14);
    }
    table.spec td {
        padding: 0.45rem 0.6rem;
        border-top: 1px solid var(--rule);
        border-right: 1px solid #E5E7EB;
        vertical-align: top;
        color: var(--ink);
        line-height: 1.4;
    }
    table.spec tr:nth-child(even) td { background: #F9FAFB; }
    .mono { font-family: var(--mono); font-size: 0.76rem; font-variant-numeric: tabular-nums; }
    /* Linear zone schematic strip */
    .strip {
        display: grid;
        grid-template-columns: repeat(4, minmax(130px, 1fr));
        border: 1px solid var(--rule-dark);
        background: #FFFFFF;
        margin: 0.4rem 0 0.65rem 0;
    }
    .strip-z {
        padding: 0.48rem 0.62rem;
        border-right: 1px solid var(--rule);
        font-size: 0.76rem;
        line-height: 1.42;
    }
    .strip-z:last-child { border-right: none; }
    .strip-hdr {
        font-family: var(--mono);
        font-size: 0.72rem;
        font-weight: 700;
        text-transform: uppercase;
        color: var(--navy);
        border-bottom: 1px solid var(--rule);
        padding-bottom: 0.2rem;
        margin-bottom: 0.25rem;
    }
    /* Flat notice lines */
    .note-danger {
        border-left: 3px solid var(--red);
        background: var(--red-bg);
        color: #7F1D1D;
        padding: 0.48rem 0.75rem;
        font-size: 0.82rem;
        margin: 0.35rem 0 0.7rem 0;
    }
    .note-empty {
        border: 1px solid var(--rule);
        border-left: 3px solid var(--navy);
        background: #FFFFFF;
        color: var(--ink);
        padding: 0.7rem 0.9rem;
        font-size: 0.83rem;
        margin: 0.4rem 0 0.8rem 0;
        line-height: 1.48;
    }
    .sb-kv {
        font-family: var(--mono);
        font-size: 0.74rem;
        line-height: 1.65;
        color: var(--ink);
        border-top: 1px solid var(--rule);
        padding-top: 0.45rem;
        margin-top: 0.4rem;
    }
    .stButton > button, .stDownloadButton > button {
        border-radius: 2px !important;
        font-weight: 600 !important;
    }
    button[data-baseweb="tab"] p {
        font-size: 0.84rem !important;
        font-weight: 600 !important;
        letter-spacing: 0.01em;
    }
    .sec-hdr {
        font-size: 1.05rem;
        font-weight: 700;
        color: var(--navy);
        margin: 0.25rem 0 0.35rem 0;
        padding-bottom: 0.2rem;
        border-bottom: 1px solid var(--rule);
    }
    .sub-hdr {
        font-size: 0.88rem;
        font-weight: 700;
        color: var(--navy);
        margin: 0.85rem 0 0.3rem 0;
    }
    .footer-refs {
        margin-top: 1.5rem;
        padding-top: 0.65rem;
        border-top: 1px solid var(--rule-dark);
        font-size: 0.74rem;
        color: var(--muted);
        line-height: 1.5;
    }
    @media (max-width: 768px) {
        .strip { grid-template-columns: 1fr 1fr; }
        .masthead-meta { text-align: left; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def tag(label: str) -> str:
    cls_map = {
        "OBSERVED": "t-obs",
        "SOURCED": "t-src",
        "DERIVED": "t-der",
        "RED CARD": "t-red",
        "CONDITIONAL": "t-amb",
        "ELIGIBLE": "t-ok",
    }
    return f'<span class="tag {cls_map.get(label, "t-der")}">{html.escape(label)}</span>'


def ledger(items: list[tuple[str, str, str, str]]) -> str:
    cells = "".join(
        f'<div class="ledger-cell">'
        f'<div class="ledger-lbl">{html.escape(lbl)}</div>'
        f'<div class="ledger-val {vcls}">{html.escape(val)}</div>'
        + (f'<div class="ledger-sub">{html.escape(sub)}</div>' if sub else "")
        + "</div>"
        for lbl, val, sub, vcls in items
    )
    return f'<div class="ledger">{cells}</div>'


def _slug(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip().lower()).strip("_") or "stretch"


def _load_csv(source) -> tuple[pd.DataFrame, list[str], list[str], int]:
    try:
        return engine.validate_observed_df(pd.read_csv(source))
    except Exception as exc:
        return pd.DataFrame(columns=engine.OBSERVED_EXPORT_COLS), [f"CSV parse error: {exc}"], [], 0


def _init_state() -> None:
    defaults = {
        "trap_in_perf": None,
        "trap_in_wall": None,
        "last_delta_t": None,
        "session_logs": [],
        "sor_df": engine.load_sor_rates(),
        "dsr_df": engine.load_cpwd_dsr_rates(),
        "dsr_base_rates": {
            str(r["item_code"]): float(r["rate_inr"])
            for _, r in engine.load_cpwd_dsr_rates(include_non_dsr_placeholders=False).iterrows()
            if pd.notna(r["rate_inr"])
        },
        "cost_index": 1.00,
        "budget_cap_inr": 500000,
        "contingency_pct": 0.0,
        "centages_pct": 0.0,
        "gst_pct": 0.0,
        "last_sor_upload_sig": None,
        "signoff_name": "",
        "signoff_designation": "Assistant Engineer (PWD / PMGSY)",
        "signoff_verified": False,
        "signoff_override_note": "",
        "uploaded_photos": [],
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


_init_state()

treatments_df = engine.load_treatments()
morth_df = engine.load_morth_baseline()
morth_2023_2024_df = engine.load_morth_2023_2024()
official_refs_df = engine.load_official_refs()

with st.sidebar:
    st.markdown("**Site Register**")
    road_class = st.selectbox("Road class", engine.ROAD_CLASSES, index=0)
    location_name = st.text_input("Location / settlement", value="", placeholder="Market or school stretch")
    chainage_or_gps = st.text_input("Chainage / GPS", value="", placeholder="km 14+200 or lat, lon")
    hgv_pct = st.number_input("HGV / bus share (%)", min_value=0.0, max_value=100.0, value=0.0, step=1.0)
    school_ped_demand = st.selectbox("Pedestrian / school demand", engine.DEMAND_LEVELS, index=1)

    lighting_present = st.checkbox("Lighting present", value=False)
    cross_drainage_ok = st.checkbox("Cross-drainage adequate", value=True)
    unpaved_shoulder_bypass = st.checkbox("Unpaved shoulder bypass risk", value=True)
    surface_wet_monsoon = st.checkbox("Wet / monsoon surface", value=False)

    with st.expander("Geometry checks"):
        approach_on_curve = st.checkbox("Approach on sharp curve", value=False)
        carriageway_ok_7m = st.checkbox("Carriageway width >= 7.0 m", value=True)
        grid_power_available = st.checkbox("Grid power reliable", value=True)

    discovered = engine.discover_observed_csvs()
    file_map = {p.name: p for p in discovered}
    with st.expander("Survey CSV import", expanded=bool(file_map)):
        primary_options = ["None (Tab 1 logs only)"] + list(file_map.keys())
        primary_choice = st.selectbox("Primary stretch", primary_options, index=0)
        primary_upload = st.file_uploader("Upload primary CSV", type=["csv"], key="primary_upload")
        include_session = st.checkbox(f"Include Tab 1 logs ({len(st.session_state['session_logs'])})", value=True)
        comp_choice = st.selectbox("Comparison / after CSV", ["None"] + list(file_map.keys()), index=0)
        comp_upload = st.file_uploader("Upload comparison CSV", type=["csv"], key="comp_upload")

primary_df = pd.DataFrame(columns=engine.OBSERVED_EXPORT_COLS)
primary_errors: list[str] = []
primary_warnings: list[str] = []
primary_flagged = 0
primary_label = "none"

if primary_upload is not None:
    primary_df, primary_errors, primary_warnings, primary_flagged = _load_csv(primary_upload)
    primary_label = primary_upload.name
elif primary_choice != primary_options[0]:
    primary_df, primary_errors, primary_warnings, primary_flagged = _load_csv(file_map[primary_choice])
    primary_label = primary_choice

if include_session and st.session_state["session_logs"]:
    sess_df, s_err, s_warn, s_flag = engine.validate_observed_df(pd.DataFrame(st.session_state["session_logs"]))
    if not sess_df.empty:
        primary_df = pd.concat([primary_df, sess_df], ignore_index=True) if not primary_df.empty else sess_df
        primary_warnings.extend(s_warn)
        primary_flagged += s_flag
        primary_label = f"{primary_label}+{len(sess_df)}" if primary_label != "none" else f"session({len(sess_df)})"
    primary_errors.extend(s_err)

comp_df = pd.DataFrame(columns=engine.OBSERVED_EXPORT_COLS)
comp_errors: list[str] = []
comp_label = "none"
if comp_upload is not None:
    comp_df, comp_errors, _, _ = _load_csv(comp_upload)
    comp_label = comp_upload.name
elif comp_choice != "None":
    comp_df, comp_errors, _, _ = _load_csv(file_map[comp_choice])
    comp_label = comp_choice

validated_sor_df, sor_summary = engine.validate_sor_rates(st.session_state["sor_df"])
base_diag = engine.compute_speed_diagnostics(primary_df)
dsr_real_count = (
    int((~st.session_state["dsr_df"]["is_non_dsr"]).sum())
    if "is_non_dsr" in st.session_state["dsr_df"].columns
    else len(st.session_state["dsr_df"])
)

with st.sidebar:
    st.markdown(
        f'<div class="sb-kv">'
        f'OBSERVED n : {base_diag["overall_n"]}<br>'
        f'CPWD DSR   : {dsr_real_count} (+2 quote)<br>'
        f'MoRTH 23-24: {len(morth_2023_2024_df)} rows<br>'
        f'SoR tpl    : {sor_summary["verified_rows"]}/{sor_summary["total_rows"]} verified<br>'
        f'Active CSV : {html.escape(primary_label)}'
        f'</div>',
        unsafe_allow_html=True,
    )
    st.markdown(f'{tag("OBSERVED")}{tag("SOURCED")}{tag("DERIVED")}', unsafe_allow_html=True)
    if primary_errors:
        st.error(f"{len(primary_errors)} invalid row(s) — see Tab 1.")
    if comp_errors:
        st.error(f"{len(comp_errors)} error(s) in comparison CSV.")

# Flat typographic masthead (no gradient box, no frosted chips)
st.markdown(
    f"""
    <div class="masthead">
        <div>
            <h1>SPEEDWISE</h1>
            <div class="masthead-sub">
                Rural speed-transition audit, IRC:99-2018 screening &amp; CPWD DSR estimate &middot;
                IIT Madras CoERS 2027, Theme 01 &middot; PWD / PMGSY
            </div>
        </div>
        <div class="masthead-meta">
            CLASS: {html.escape(road_class)} &nbsp;|&nbsp;
            HGV: {hgv_pct:.0f}% &nbsp;|&nbsp;
            n = {base_diag['overall_n']} &nbsp;|&nbsp;
            DSR: {dsr_real_count} &nbsp;|&nbsp;
            SYNTHETIC ROWS: 0
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "1. Field Survey",
    "2. Speed Check",
    "3. IRC:99 Screen",
    "4. DSR Estimate",
    "5. Impact & PDF",
])

# TAB 1 — Field Speed Survey
with tab1:
    st.markdown(f'<div class="sec-hdr">Two-Mark Roadside / Video Trap Logger {tag("OBSERVED")}</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="note-danger">'
        '<strong>SAFETY:</strong> Do not stand beside live 80+ km/h lanes. Time vehicles from an overbridge, '
        'footpath setback, or fixed-frame video timestamp. Use trap length &ge; 50 m whenever speeds exceed 70 km/h.'
        '</div>',
        unsafe_allow_html=True,
    )

    c1, c2, c3 = st.columns(3)
    with c1:
        t_stretch = st.text_input("Stretch name", value=location_name or "stretch_a", key="t_stretch")
        t_zone = st.selectbox("Zone", engine.ZONES, key="t_zone")
        t_dir = st.selectbox("Direction", engine.DIRECTIONS, key="t_dir")
    with c2:
        t_class = st.selectbox("Vehicle class", engine.VEHICLE_CLASSES, key="t_class")
        t_trap_preset = st.selectbox("Trap length", ["30 m", "50 m", "Custom"], index=1, key="t_trap_preset")
        t_trap_m = 30.0 if t_trap_preset == "30 m" else (50.0 if t_trap_preset == "50 m" else st.number_input("Custom length (m)", min_value=5.0, max_value=500.0, value=40.0, step=1.0))
        t_weather = st.selectbox("Light / weather", engine.LIGHT_WEATHER_OPTIONS, key="t_weather")
    with c3:
        t_vantage = st.selectbox("Vantage", engine.VANTAGES, key="t_vantage")
        t_media_ref = st.text_input("Video / photo ref", value="", placeholder="clip01.mp4 00:01:12.40", key="t_media_ref")
        t_notes = st.text_input("Notes", value="", placeholder="school dispersal, glare", key="t_notes")

    b1, b2, b3, b4 = st.columns([1, 1, 1, 2.4])
    with b1:
        if st.button("Mark IN", type="primary", width="stretch"):
            st.session_state["trap_in_perf"] = time.perf_counter()
            st.session_state["trap_in_wall"] = datetime.now().isoformat(timespec="seconds")
    with b2:
        if st.button("Mark OUT", width="stretch"):
            if st.session_state["trap_in_perf"] is not None:
                st.session_state["last_delta_t"] = round(time.perf_counter() - st.session_state["trap_in_perf"], 3)
                st.session_state["trap_in_perf"] = None
            else:
                st.warning("Press Mark IN first.")
    with b3:
        if st.button("Reset", width="stretch"):
            st.session_state["trap_in_perf"] = None
            st.session_state["last_delta_t"] = None
    with b4:
        default_dt = float(st.session_state["last_delta_t"]) if st.session_state["last_delta_t"] else 0.0
        dt_input = st.number_input("Elapsed Δt (s)", min_value=0.0, max_value=600.0, value=default_dt, step=0.01, format="%.3f")

    if st.session_state["trap_in_perf"] is not None:
        st.info(f"Running since {st.session_state['trap_in_wall']} — press Mark OUT at exit mark.")

    if dt_input > 0:
        calc = engine.compute_trap_speed(t_trap_m, dt_input)
        hi_txt = f"{calc['v_high_kmh']:.1f} km/h" if calc["v_high_kmh"] is not None else "unbounded"
        err_txt = f"±{calc['error_pct']:.1f}%" if calc["error_pct"] is not None else "∞"
        err_cls = "val-red" if (calc["error_pct"] is None or calc["error_pct"] > 15) else ""
        st.markdown(
            ledger([
                ("Speed (d/Δt × 3.6)", f"{calc['speed_kmh']:.1f} km/h", f"{t_trap_m:.0f} m / {dt_input:.3f} s", ""),
                ("Lower (Δt + 0.2 s)", f"{calc['v_low_kmh']:.1f} km/h", "", ""),
                ("Upper (Δt − 0.2 s)", hi_txt, "", "val-amber" if calc["v_high_kmh"] is None else ""),
                ("Error (±0.2 s)", err_txt, t_weather, err_cls),
            ]),
            unsafe_allow_html=True,
        )
        if calc["trap_warning"]:
            st.warning(calc["trap_warning"])
        if calc["outlier_flag"]:
            st.warning("Outside [2, 180] km/h — verify trap length and Δt before logging.")
        if t_weather in ("Night/Glare", "Rain/Wet", "Fog"):
            st.info(f"{t_weather}: manual timing error may exceed ±0.2 s.")

        if st.button("Log OBSERVED Reading", type="primary"):
            rec = {
                "record_id": f"OBS-{len(st.session_state['session_logs']) + 1:03d}",
                "timestamp_iso": datetime.now().isoformat(timespec="seconds"),
                "stretch_name": t_stretch.strip() or "unnamed_stretch",
                "road_class": road_class,
                "chainage_or_gps": chainage_or_gps.strip(),
                "zone": t_zone,
                "direction": t_dir,
                "vehicle_class": t_class,
                "trap_length_m": t_trap_m,
                "delta_t_s": dt_input,
                "speed_kmh": calc["speed_kmh"],
                "v_low_kmh": calc["v_low_kmh"],
                "v_high_kmh": calc["v_high_kmh"],
                "error_pct": calc["error_pct"],
                "light_weather": t_weather,
                "vantage": t_vantage,
                "video_or_photo_ref": t_media_ref.strip(),
                "notes": t_notes.strip(),
                "provenance": "OBSERVED",
            }
            st.session_state["session_logs"].append(rec)
            st.session_state["last_delta_t"] = None
            st.rerun()

    st.markdown('<div class="sub-hdr">Session Log</div>', unsafe_allow_html=True)
    if st.session_state["session_logs"]:
        sess_out_df = pd.DataFrame(st.session_state["session_logs"])
        st.dataframe(sess_out_df, width="stretch", hide_index=True)
        ec1, ec2, ec3 = st.columns(3)
        ec1.download_button(
            "Download Excel (.xlsx)",
            data=xlsx_export.build_xlsx([{
                "name": "Observations",
                "headers": list(sess_out_df.columns),
                "rows": sess_out_df.values.tolist(),
                "formats": ["dec2" if c in ("trap_length_m", "delta_t_s", "speed_kmh") else "text" for c in sess_out_df.columns],
            }]),
            file_name=f"{_slug(t_stretch)}_observed.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
        if ec2.button("Save to data/observed/", width="stretch"):
            engine.OBSERVED_DIR.mkdir(parents=True, exist_ok=True)
            out_path = engine.OBSERVED_DIR / f"{_slug(t_stretch)}_observed.csv"
            sess_out_df.to_csv(out_path, index=False)
            st.success(f"Saved: data/observed/{out_path.name}")
        if ec3.button("Clear Session", width="stretch"):
            st.session_state["session_logs"] = []
            st.rerun()
    else:
        st.caption("No readings logged in this session.")

    with st.expander("Schema Template & CSV Validation Report"):
        st.download_button(
            "Download blank template (.xlsx)",
            data=xlsx_export.build_xlsx([{
                "name": "Observations",
                "headers": list(engine.OBSERVED_EXPORT_COLS),
                "rows": [],
                "formats": ["text"] * len(engine.OBSERVED_EXPORT_COLS),
            }]),
            file_name="template_speed_trap.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        if primary_errors:
            st.error("Rejected rows:")
            for e in primary_errors[:25]:
                st.write(f"- {e}")
        if primary_warnings:
            st.warning(f"Warnings ({len(primary_warnings)}):")
            for w in primary_warnings[:20]:
                st.write(f"- {w}")
        if not primary_df.empty:
            st.caption(f"Validated {len(primary_df)} OBSERVED row(s); {primary_flagged} flagged for review.")

# TAB 2 — Speed Profile Diagnostics
with tab2:
    st.markdown(f'<div class="sec-hdr">Operating Speed Profile &amp; Transition Diagnostics {tag("DERIVED")} {tag("OBSERVED")}</div>', unsafe_allow_html=True)
    if primary_df.empty:
        st.markdown(
            '<div class="note-empty">'
            '0 readings loaded. Log vehicle timings in <strong>1. Field Survey</strong> or upload a real CSV under '
            '<em>Survey CSV import</em> in the sidebar. Target n &ge; 30 per zone across both Car/SUV and 2W/Agri classes.'
            '</div>',
            unsafe_allow_html=True,
        )
    else:
        fc1, fc2 = st.columns([1, 2])
        dir_filter = fc1.selectbox("Direction", ["All"] + engine.DIRECTIONS, key="diag_dir")
        avail_classes = sorted(primary_df["vehicle_class"].unique().tolist())
        class_filter = fc2.multiselect("Vehicle classes", avail_classes, default=avail_classes, key="diag_classes")

        diag = engine.compute_speed_diagnostics(primary_df, direction_filter=dir_filter, class_filter=class_filter)
        if not diag["has_data"]:
            st.warning("No readings match active filters.")
        else:
            for hw in diag["honesty_warnings"]:
                st.warning(hw)

            st.markdown(
                ledger([
                    ("Sample (n)", str(diag["overall_n"]), "Target >= 30/zone", "val-amber" if diag["overall_n"] < 30 else "val-green"),
                    ("V85", f"{diag['overall_v85']:.1f} km/h", "85th percentile", ""),
                    ("V50", f"{diag['overall_v50']:.1f} km/h", "Median", ""),
                    ("Mean ±0.2 s Err", f"±{diag['mean_err_pct']:.1f}%" if diag["mean_err_pct"] is not None else "∞", "Manual tap bound", ""),
                ]),
                unsafe_allow_html=True,
            )

            zdf = diag["zone_summary"]
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(
                    x=zdf["zone"], y=zdf["v85"], mode="lines+markers+text",
                    name="V85 (km/h)",
                    text=[f"{r['v85']:.1f} (n={int(r['n'])})" for _, r in zdf.iterrows()],
                    textposition="top center",
                    line=dict(color="#0F223D", width=2.5),
                    marker=dict(size=8, color="#991B1B"),
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=zdf["zone"], y=zdf["v50"], mode="lines+markers+text",
                    name="V50 (km/h)",
                    text=[f"{r['v50']:.1f}" for _, r in zdf.iterrows()],
                    textposition="bottom center",
                    line=dict(color="#065F46", width=2, dash="dash"),
                    marker=dict(size=7, color="#065F46"),
                )
            )
            fig.update_layout(
                title=dict(text="Zone Operating Speed Profile (OBSERVED)", font=dict(size=13, color="#0F223D")),
                xaxis_title="Zone",
                yaxis_title="Speed (km/h)",
                template="plotly_white",
                paper_bgcolor="#FFFFFF",
                plot_bgcolor="#FFFFFF",
                font=dict(color="#111827", size=11),
                height=390,
                legend=dict(orientation="h", yanchor="top", y=-0.26, xanchor="center", x=0.5),
                margin=dict(l=55, r=25, t=48, b=96),
            )
            st.plotly_chart(fig, width="stretch")

            d1, d2 = st.columns(2)
            with d1:
                st.markdown('<div class="sub-hdr">Lamm Design Consistency (|ΔV85|)</div>', unsafe_allow_html=True)
                if diag["lamm_transitions"]:
                    st.dataframe(pd.DataFrame(diag["lamm_transitions"]), width="stretch", hide_index=True)
                    st.caption("≤10 Good | 10–20 Fair | >20 km/h Poor (Lamm et al., 1999).")
                else:
                    st.caption("Requires ≥ 2 observed zones.")
            with d2:
                st.markdown('<div class="sub-hdr">Gateway Decay &amp; Inter-Class Gap</div>', unsafe_allow_html=True)
                gw = diag["gateway_decay"]
                ic = diag["inter_class_gap"]
                st.markdown(
                    f'<table class="spec">'
                    f'<tr><th style="width:36%;">Metric</th><th>Reading</th></tr>'
                    f'<tr><td>Gateway Decay (Core − Gateway)</td><td class="mono">{html.escape(gw["status_message"])}</td></tr>'
                    f'<tr><td>Inter-Class Gap (Car V85 − 2W/Agri V50)</td><td class="mono">{html.escape(ic["status_message"])}</td></tr>'
                    f'</table>',
                    unsafe_allow_html=True,
                )

            with st.expander(f"Zone Summary, Weather Split & Validated Rows (n={diag['overall_n']})"):
                zc1, zc2 = st.columns([2.2, 1])
                zc1.dataframe(zdf, width="stretch", hide_index=True)
                zc2.dataframe(
                    pd.DataFrame([{"Condition": k, "n": v} for k, v in diag["weather_split"].items()]),
                    width="stretch",
                    hide_index=True,
                )
                st.dataframe(diag["filtered_df"], width="stretch", hide_index=True)

# TAB 3 — IRC:99-2018 Red-Card Screener (Dense Audit Sheet Table)
with tab3:
    st.markdown(f'<div class="sec-hdr">IRC:99-2018 Eligibility &amp; Red-Card Audit {tag("DERIVED")} {tag("SOURCED")}</div>', unsafe_allow_html=True)
    approach_v85: float | None = None
    speed_source_mode = "NO_SPEED_DATA"
    if base_diag["has_data"]:
        zsum = base_diag["zone_summary"].set_index("zone")
        if "Upstream" in zsum.index:
            approach_v85, zone_used = float(zsum.loc["Upstream", "v85"]), "Upstream"
        elif "Gateway" in zsum.index:
            approach_v85, zone_used = float(zsum.loc["Gateway", "v85"]), "Gateway"
        else:
            approach_v85, zone_used = float(base_diag["overall_v85"]), "Overall"
        speed_source_mode = "OBSERVED"
        st.caption(f"Speed input: OBSERVED {zone_used} V85 = {approach_v85:.1f} km/h (n={base_diag['overall_n']}).")
    else:
        confirm_est = st.checkbox(
            "Pre-survey mode: confirm V85 / HGV% are site estimates pending measurement (not OBSERVED).",
            value=False,
        )
        if confirm_est:
            approach_v85 = float(st.number_input("Site estimate — approach V85 (km/h)", min_value=15.0, max_value=130.0, value=60.0, step=1.0))
            speed_source_mode = "CONTEXT_ESTIMATE"
            st.caption(f"Speed input: CONTEXT_ESTIMATE V85 = {approach_v85:.0f} km/h.")

    corridor_ctx = {
        "road_class": road_class,
        "location_name": location_name or "Unspecified",
        "chainage_or_gps": chainage_or_gps or "Unspecified",
        "hgv_pct": hgv_pct,
        "approach_v85": approach_v85,
        "lighting_present": lighting_present,
        "cross_drainage_ok": cross_drainage_ok,
        "unpaved_shoulder_bypass": unpaved_shoulder_bypass,
        "surface_wet_monsoon": surface_wet_monsoon,
        "school_ped_demand": school_ped_demand,
        "approach_on_curve": approach_on_curve,
        "carriageway_width_ok_7m": carriageway_ok_7m,
        "grid_power_available": grid_power_available,
        "speed_source_mode": speed_source_mode,
    }
    screened_df = engine.screen_treatments(treatments_df, corridor_ctx)

    sc_red = int((screened_df["status"] == "RED CARD").sum())
    sc_amb = int((screened_df["status"] == "CONDITIONAL").sum())
    sc_ok = int((screened_df["status"] == "ELIGIBLE").sum())
    st.markdown(
        ledger([
            ("Red Card (Vetoed)", str(sc_red), "Do not build", "val-red" if sc_red else ""),
            ("Conditional", str(sc_amb), "Bundle safeguards", "val-amber" if sc_amb else ""),
            ("Eligible", str(sc_ok), "Passes gates", "val-green" if sc_ok else ""),
            ("Speed Mode", speed_source_mode, "Exact clause check in IRC PDF", ""),
        ]),
        unsafe_allow_html=True,
    )

    # Compact linear zone placement strip
    zone_v85_map: dict[str, str] = {}
    if base_diag["has_data"]:
        for _, zr in base_diag["zone_summary"].iterrows():
            zone_v85_map[str(zr["zone"])] = f"V85 {zr['v85']:.1f} (n={int(zr['n'])})"
    zone_tx_map = {
        "Upstream": ("T4", "T5", "T7"),
        "Gateway": ("T4", "T5", "T6", "T9"),
        "Settlement Core": ("T1", "T2", "T3", "T6", "T8", "T9"),
        "Exit": ("T5", "T9"),
    }
    st_lookup = {str(r["treatment_id"]): str(r["status"]) for _, r in screened_df.iterrows()}
    strip_cells = ""
    for zname, arrow in (("Upstream", " ->"), ("Gateway", " ->"), ("Settlement Core", " ->"), ("Exit", "")):
        ok_ids = [t for t in zone_tx_map[zname] if st_lookup.get(t) in ("ELIGIBLE", "CONDITIONAL")]
        veto_ids = [t for t in zone_tx_map[zname] if st_lookup.get(t) == "RED CARD"]
        veto_line = f'<div style="color:#991B1B;font-weight:700;">VETO: {html.escape(", ".join(veto_ids))}</div>' if veto_ids else ""
        strip_cells += (
            f'<div class="strip-z">'
            f'<div class="strip-hdr">{html.escape(zname + arrow)}</div>'
            f'<div class="mono">{html.escape(zone_v85_map.get(zname, "No data"))}</div>'
            f'<div style="color:#065F46;font-weight:600;">USE: {html.escape(", ".join(ok_ids) or "None")}</div>'
            f'{veto_line}</div>'
        )
    st.markdown(f'<div class="strip">{strip_cells}</div>', unsafe_allow_html=True)

    # Scannable IRC audit table (replaces 9 puffy stacked cards)
    audit_rows = ""
    for _, row in screened_df.iterrows():
        prereq = row["prerequisite_ids"].replace(";", ", ") if row["prerequisite_ids"] else "—"
        audit_rows += (
            f'<tr>'
            f'<td class="mono" style="font-weight:700;">{html.escape(row["treatment_id"])}</td>'
            f'<td><strong>{html.escape(row["name"])}</strong><br><span class="mono" style="color:#4B5563;">{html.escape(row["irc_ref"])}</span></td>'
            f'<td>{tag(row["status"])}<br><span style="font-size:0.72rem;color:#4B5563;">Bundle: {html.escape(prereq)}</span></td>'
            f'<td>{html.escape(row["safety_reason"])}<br><span style="font-size:0.73rem;color:#4B5563;">{html.escape(row["env_note"])}</span></td>'
            f'<td>{html.escape(row["compliant_alternative"])}<br><span style="font-size:0.72rem;color:#4B5563;">O&amp;M: {html.escape(row["maintenance_note"])}</span></td>'
            f'</tr>'
        )
    st.markdown(
        f'<table class="spec">'
        f'<thead><tr>'
        f'<th style="width:5%;">ID</th>'
        f'<th style="width:20%;">Treatment / Code</th>'
        f'<th style="width:12%;">Status</th>'
        f'<th style="width:35%;">Rule Trigger &amp; Site Checks</th>'
        f'<th style="width:28%;">Compliant Alternative &amp; Upkeep</th>'
        f'</tr></thead><tbody>{audit_rows}</tbody></table>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="sub-hdr">Engineer Sign-Off (Printed in PDF Brief)</div>', unsafe_allow_html=True)
    so1, so2 = st.columns(2)
    st.session_state["signoff_name"] = so1.text_input("Engineer name", value=st.session_state["signoff_name"])
    st.session_state["signoff_designation"] = so1.text_input("Designation", value=st.session_state["signoff_designation"])
    st.session_state["signoff_verified"] = so2.checkbox("Geometry, drainage & sightlines verified on site", value=st.session_state["signoff_verified"])
    st.session_state["signoff_override_note"] = so2.text_area("Override / audit note", value=st.session_state["signoff_override_note"], height=68)

# TAB 4 — CPWD DSR BoQ & State SoR Estimate
with tab4:
    st.markdown(f'<div class="sec-hdr">CPWD DSR BoQ &amp; State SoR Estimate {tag("SOURCED")} {tag("DERIVED")}</div>', unsafe_allow_html=True)
    st.caption("18 original Delhi base prices matched to CPWD Civil 2023 and Electrical 2025. Check amendments and local applicability before tender. Two items need quotes.")

    r1a, r1b, r1c, r1d = st.columns([1, 1, 1, 2.2])
    if r1a.button("₹2 Lakh", width="stretch"):
        st.session_state["budget_cap_inr"] = 200000
    if r1b.button("₹5 Lakh", width="stretch"):
        st.session_state["budget_cap_inr"] = 500000
    if r1c.button("₹12 Lakh", width="stretch"):
        st.session_state["budget_cap_inr"] = 1200000
    with r1d:
        cost_index = st.number_input(
            "Regional Cost Index (1.00 = Delhi base)",
            min_value=0.10, max_value=3.00, value=float(st.session_state["cost_index"]), step=0.01, format="%.2f",
        )
        st.session_state["cost_index"] = cost_index
    budget_cap = st.slider("Budget cap (₹)", min_value=50000, max_value=2500000, value=int(st.session_state["budget_cap_inr"]), step=25000, format="₹%d")
    st.session_state["budget_cap_inr"] = budget_cap

    st.caption(
        f"Adjusted Rate = CPWD DSR Rate × {cost_index:.2f}  |  Mapping: T3→16.75+16.69 · T4→16.62/16.48.1 · "
        "T5→16.59.2/16.59.1/16.61/16.60.1 · T6→16.50 + blinker quote · T7→rumble strip quote · "
        "T8→16.68+16.69+16.90 · T9→8.21.1 (+12.3.1/12.3.2, 8.20.1/8.20.5, 16.63, 16.65)."
    )

    dsr_edit_cols = [
        "item_code", "schedule_doc", "mapped_treatments", "intervention_label",
        "unit", "rate_inr", "qty", "annual_om_inr", "replacement_years",
        "replacement_inr", "source_url",
    ]
    dsr_present = [c for c in dsr_edit_cols if c in st.session_state["dsr_df"].columns]
    dsr_editor_key = f"dsr_editor_{st.session_state.get('last_sor_upload_sig') or 'default'}"
    edited_dsr = st.data_editor(
        st.session_state["dsr_df"][dsr_present],
        width="stretch",
        hide_index=True,
        disabled=[c for c in ("item_code", "schedule_doc", "mapped_treatments", "unit", "source_url") if c in dsr_present],
        column_config={
            "item_code": st.column_config.TextColumn("Code"),
            "schedule_doc": st.column_config.TextColumn("Schedule"),
            "mapped_treatments": st.column_config.TextColumn("Tx"),
            "intervention_label": st.column_config.TextColumn("Item"),
            "unit": st.column_config.TextColumn("Unit"),
            "rate_inr": st.column_config.NumberColumn("Base ₹", min_value=0.0, format="%.2f"),
            "qty": st.column_config.NumberColumn("Qty", min_value=0.0, step=1.0, format="%.2f"),
            "annual_om_inr": st.column_config.NumberColumn("O&M/yr/u ₹", min_value=0.0, format="%.2f"),
            "replacement_years": st.column_config.NumberColumn("Cycle (yr)", min_value=0.5, max_value=50.0, format="%.1f"),
            "replacement_inr": st.column_config.NumberColumn("Repl./u ₹", min_value=0.0, format="%.2f"),
            "source_url": st.column_config.LinkColumn("Source", display_text="Schedule source"),
        },
        key=dsr_editor_key,
    )
    merged_dsr = st.session_state["dsr_df"].copy()
    for c in dsr_present:
        merged_dsr[c] = edited_dsr[c].values
    st.session_state["dsr_df"] = merged_dsr

    vetoed_ids_active = screened_df.loc[screened_df["status"] == "RED CARD", "treatment_id"].tolist()
    dsr_boq_df, dsr_boq_summary = engine.compute_dsr_boq(
        merged_dsr, cost_index=float(cost_index), budget_cap_inr=float(budget_cap), vetoed_ids=vetoed_ids_active
    )

    cap_prefix = "Partial DSR " if dsr_boq_summary["unquoted_nonzero_items"] else ""
    lc_disp = engine.format_inr(dsr_boq_summary["lifecycle_5yr_inr"]) if dsr_boq_summary["lifecycle_5yr_inr"] is not None else "Capital Only — O&M TBD"
    if dsr_boq_summary["active_items"] == 0:
        cap_stat, cap_cls = "qty = 0", ""
    elif dsr_boq_summary["within_budget"] is None:
        cap_stat, cap_cls = "Quote pending", "val-amber"
    elif dsr_boq_summary["within_budget"]:
        cap_stat, cap_cls = f"Within ({engine.format_inr(budget_cap - (dsr_boq_summary['capital_total_inr'] or 0.0))} left)", "val-green"
    else:
        cap_stat, cap_cls = f"Over +{engine.format_inr((dsr_boq_summary['capital_total_inr'] or 0.0) - budget_cap)}", "val-red"

    st.markdown(
        ledger([
            ("Active Items", str(dsr_boq_summary["active_items"]), "qty > 0", ""),
            (f"{cap_prefix}Capital", engine.format_inr(dsr_boq_summary["capital_total_inr"]), f"DSR × {cost_index:.2f}", ""),
            ("5-Yr Lifecycle", lc_disp, "O&M blank by default", "val-amber" if dsr_boq_summary["lifecycle_5yr_inr"] is None else "val-green"),
            ("Budget Cap", cap_stat, engine.format_inr(budget_cap), cap_cls),
        ]),
        unsafe_allow_html=True,
    )

    if dsr_boq_summary["unquoted_nonzero_items"]:
        st.warning("NON_DSR_MARKET_RATE quote missing: " + ", ".join(dsr_boq_summary["unquoted_nonzero_items"]))
    if dsr_boq_summary["vetoed_selected_items"]:
        st.error("RED-CARD item selected: " + ", ".join(dsr_boq_summary["vetoed_selected_items"]))
    for _, dr in merged_dsr.iterrows():
        code = str(dr.get("item_code", "")).strip()
        if code in st.session_state["dsr_base_rates"] and pd.notna(dr.get("rate_inr")):
            if abs(float(dr["rate_inr"]) - st.session_state["dsr_base_rates"][code]) > 0.01:
                st.info(f"{code} base rate edited ({st.session_state['dsr_base_rates'][code]:.2f} -> {float(dr['rate_inr']):.2f}).")

    with st.expander("PWD Abstract-of-Cost Overheads (defaults 0.0%)"):
        ac1, ac2, ac3 = st.columns(3)
        st.session_state["contingency_pct"] = ac1.number_input("Contingencies (%)", min_value=0.0, max_value=50.0, value=float(st.session_state["contingency_pct"]), step=0.5, format="%.2f")
        st.session_state["centages_pct"] = ac2.number_input("Work-charged / centages (%)", min_value=0.0, max_value=50.0, value=float(st.session_state["centages_pct"]), step=0.5, format="%.2f")
        st.session_state["gst_pct"] = ac3.number_input("GST (%)", min_value=0.0, max_value=28.0, value=float(st.session_state["gst_pct"]), step=1.0, format="%.2f")
    abstract_cost = engine.compute_abstract_of_cost(
        dsr_boq_summary["capital_total_inr"],
        contingency_pct=float(st.session_state["contingency_pct"]),
        centages_pct=float(st.session_state["centages_pct"]),
        gst_pct=float(st.session_state["gst_pct"]),
    )
    if abstract_cost["available"] and dsr_boq_summary["active_items"] > 0 and (
        abstract_cost["contingency_pct"] > 0 or abstract_cost["centages_pct"] > 0 or abstract_cost["gst_pct"] > 0
    ):
        st.dataframe(
            pd.DataFrame([
                {"Line": "A. Base Works Subtotal", "%": "—", "Amount": engine.format_inr(abstract_cost["base_capital_inr"])},
                {"Line": "B. Contingencies", "%": f"{abstract_cost['contingency_pct']:.2f}%", "Amount": engine.format_inr(abstract_cost["contingency_inr"])},
                {"Line": "C. Dept. / Work-Charged Centages", "%": f"{abstract_cost['centages_pct']:.2f}%", "Amount": engine.format_inr(abstract_cost["centages_inr"])},
                {"Line": "D. Subtotal Before GST", "%": "—", "Amount": engine.format_inr(abstract_cost["subtotal_pre_gst_inr"])},
                {"Line": "E. GST", "%": f"{abstract_cost['gst_pct']:.2f}%", "Amount": engine.format_inr(abstract_cost["gst_inr"])},
                {"Line": "F. Grand Sanction Estimate", "%": "—", "Amount": engine.format_inr(abstract_cost["grand_total_inr"])},
            ]),
            width="stretch",
            hide_index=True,
        )

    with st.expander("Swap State SoR CSV (Gujarat R&B / Odisha / custom)"):
        sor_upload = st.file_uploader("Upload State SoR CSV", type=["csv"], key="sor_upload")
        if sor_upload is not None:
            upload_sig = f"{sor_upload.name}:{sor_upload.size}"
            if st.session_state.get("last_sor_upload_sig") != upload_sig:
                try:
                    up_df = pd.read_csv(sor_upload, dtype=str).fillna("")
                    if "item_code" in up_df.columns and "rate_inr" in up_df.columns:
                        up_df["rate_inr"] = pd.to_numeric(up_df["rate_inr"], errors="coerce")
                        up_df["mapped_treatments"] = up_df["item_code"].astype(str).str.strip().map(lambda c: engine.DSR_TREATMENT_MAP.get(c, ""))
                        up_df["is_non_dsr"] = up_df["item_code"].astype(str).str.strip().eq("NON_DSR_MARKET_RATE")
                        up_df["qty"] = pd.to_numeric(up_df["qty"], errors="coerce").fillna(0.0) if "qty" in up_df.columns else 0.0
                        for col in ("annual_om_inr", "replacement_years", "replacement_inr"):
                            up_df[col] = pd.to_numeric(up_df[col], errors="coerce") if col in up_df.columns else np.nan
                        st.session_state["dsr_df"] = up_df
                    else:
                        for col in ("capital_inr", "annual_om_inr", "replacement_years", "replacement_inr"):
                            if col in up_df.columns:
                                up_df[col] = pd.to_numeric(up_df[col], errors="coerce")
                        if "verified_flag" in up_df.columns:
                            up_df["verified_flag"] = up_df["verified_flag"].apply(engine._parse_bool)
                        st.session_state["sor_df"] = up_df
                    st.session_state["last_sor_upload_sig"] = upload_sig
                    st.success(f"Loaded {sor_upload.name}")
                except Exception as exc:
                    st.error(f"Could not read SoR CSV: {exc}")

    with st.expander(f"Adjusted Rates (× {cost_index:.2f}) & Export BoQ Excel"):
        show_cols = [c for c in ("item_code", "schedule_doc", "unit", "rate_inr", "adjusted_rate_inr", "qty", "capital_total_inr", "lifecycle_5yr_inr", "lifecycle_status") if c in dsr_boq_df.columns]
        st.dataframe(dsr_boq_df[show_cols], width="stretch", hide_index=True)
        boq_cols = list(dsr_boq_df.columns)
        boq_fmts = ["inr" if c in ("rate_inr", "adjusted_rate_inr", "capital_total_inr", "annual_om_inr", "replacement_inr", "lifecycle_5yr_inr") else ("dec2" if c == "qty" else ("dec1" if c == "replacement_years" else "text")) for c in boq_cols]
        st.download_button(
            "Download BoQ Excel (.xlsx)",
            data=xlsx_export.build_xlsx([{"name": "BoQ & Rates", "headers": boq_cols, "rows": dsr_boq_df.values.tolist(), "formats": boq_fmts}]),
            file_name="speedwise_cpwd_dsr_boq.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    if not official_refs_df.empty:
        with st.expander("Official cpwd.gov.in PDFs, Cost Index OMs & Warranty Guidance"):
            st.caption(
                "Delhi BCI circulars on cpwd.gov.in use PAR-2025 (01.04.2025 = 100) as base: 97 (01.10.2025), 101 (01.04.2026), 111 (01.10.2026). "
                "Do NOT apply PAR-2025 index directly to DSR-2023 rates without rebasing. "
                "Warranty/life bands are reference guidance only — annual O&M remains blank until verified quotes are entered."
            )
            st.dataframe(
                official_refs_df[official_refs_df["category"].isin(["CPWD DSR PDF", "CPWD Cost Index", "CPWD Regional CI", "Warranty / Life"])],
                width="stretch",
                hide_index=True,
                column_config={"source_url": st.column_config.LinkColumn("Official URL", display_text="Open")},
            )

    validated_sor_df, sor_summary = engine.validate_sor_rates(st.session_state["sor_df"])
    optimizer_result = engine.optimize_packages(
        screened_df, validated_sor_df, budget_cap_inr=float(budget_cap), has_observed_speeds=base_diag["has_data"]
    )
    with st.expander(f"9-Treatment State SoR Template Gate ({sor_summary['verified_rows']}/{sor_summary['total_rows']} verified)"):
        editable_cols = [c for c in ("treatment_id", "treatment_name", "unit_basis", "capital_inr", "annual_om_inr", "replacement_years", "replacement_inr", "source_doc", "source_page_or_item", "effective_date", "verified_flag") if c in st.session_state["sor_df"].columns]
        edited_sor = st.data_editor(
            st.session_state["sor_df"][editable_cols],
            width="stretch", hide_index=True, disabled=["treatment_id", "treatment_name"],
            column_config={
                "capital_inr": st.column_config.NumberColumn("Capital ₹", min_value=0.0, format="%.0f"),
                "annual_om_inr": st.column_config.NumberColumn("O&M/yr ₹", min_value=0.0, format="%.0f"),
                "replacement_years": st.column_config.NumberColumn("Cycle (yr)", min_value=0.5, max_value=50.0, format="%.1f"),
                "replacement_inr": st.column_config.NumberColumn("Repl. ₹", min_value=0.0, format="%.0f"),
                "verified_flag": st.column_config.CheckboxColumn("Verified"),
            },
            key=f"sor_editor_{st.session_state.get('last_sor_upload_sig') or 'default'}",
        )
        merged_sor = st.session_state["sor_df"].copy()
        for c in editable_cols:
            merged_sor[c] = edited_sor[c].values
        st.session_state["sor_df"] = merged_sor
        validated_sor_df, sor_summary = engine.validate_sor_rates(merged_sor)
        optimizer_result = engine.optimize_packages(
            screened_df, validated_sor_df, budget_cap_inr=float(budget_cap), has_observed_speeds=base_diag["has_data"]
        )
        p_rows = "".join(
            f'<tr><td><strong>{html.escape(p["package"])}</strong></td>'
            f'<td class="mono">{html.escape(", ".join(p["treatment_ids"]) or "None")}</td>'
            f'<td class="mono">{html.escape(engine.format_inr(p["capital_total_inr"]))}</td>'
            f'<td class="mono">{html.escape(engine.format_inr(p["lifecycle_5yr_inr"]))}</td>'
            f'<td>{html.escape(p["status_message"])}</td></tr>'
            for p in optimizer_result["packages"]
        )
        st.markdown(
            f'<table class="spec"><thead><tr><th>Package</th><th>Items</th><th>Capital</th><th>5-Yr Lifecycle</th><th>Status</th></tr></thead><tbody>{p_rows}</tbody></table>',
            unsafe_allow_html=True,
        )
        sor_cols = list(validated_sor_df.columns)
        sor_fmts = ["inr" if c in ("capital_inr", "annual_om_inr", "replacement_inr") else ("dec1" if c == "replacement_years" else "text") for c in sor_cols]
        st.download_button(
            "Download 9-Row Excel Template (.xlsx)",
            data=xlsx_export.build_xlsx([{"name": "State SoR Rates", "headers": sor_cols, "rows": validated_sor_df.values.tolist(), "formats": sor_fmts}]),
            file_name="state_sor_rates.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    with st.expander("Attach 1–6 site photos for PDF export"):
        photo_file = st.file_uploader("Upload PNG/JPG", type=["png", "jpg", "jpeg"], key="photo_up")
        pc1, pc2, pc3 = st.columns(3)
        ph_label = pc1.text_input("Label", value="Before — Approach", key="ph_label")
        ph_date = pc2.text_input("Date", value=datetime.now().strftime("%Y-%m-%d"), key="ph_date")
        ph_gps = pc3.text_input("Chainage / GPS", value=chainage_or_gps, key="ph_gps")
        ph_notes = st.text_input("Notes", value="", key="ph_notes")
        if photo_file is not None and st.button("Attach to PDF", disabled=len(st.session_state["uploaded_photos"]) >= 6):
            st.session_state["uploaded_photos"].append({"label": ph_label, "date": ph_date, "gps": ph_gps, "notes": ph_notes, "bytes": photo_file.getvalue()})
            st.success(f"Attached ({len(st.session_state['uploaded_photos'])} total).")
        if st.session_state["uploaded_photos"] and st.button("Clear Photos"):
            st.session_state["uploaded_photos"] = []
            st.rerun()

# TAB 5 — Impact Model, Failure Audit & A4 PDF
with tab5:
    st.markdown(f'<div class="sec-hdr">Impact Model, Limitations &amp; PDF Brief {tag("SOURCED")} {tag("DERIVED")}</div>', unsafe_allow_html=True)

    comp_res = engine.compare_two_observed(primary_df, comp_df, label_a=primary_label, label_b=comp_label) if (not primary_df.empty and not comp_df.empty) else None
    if comp_res and comp_res.get("available"):
        st.markdown(f'<div class="sub-hdr">Repeat Before / After Comparison {tag("OBSERVED")}</div>', unsafe_allow_html=True)
        st.markdown(
            ledger([
                ("ΔV85 (B − A)", f"{comp_res['delta_v85']:+.1f} km/h", f"{comp_res['v85_a']:.1f} -> {comp_res['v85_b']:.1f}", ""),
                ("Δn", f"{comp_res['delta_n']:+d}", f"A={comp_res['n_a']} B={comp_res['n_b']}", ""),
                ("Δ max |ΔV85|", f"{comp_res['delta_max_abs_lamm']:+.1f}" if comp_res["delta_max_abs_lamm"] is not None else "N/A", "Lamm", ""),
                ("Δ Rebound", f"{comp_res['delta_gateway_rebound']:+.1f}" if comp_res["delta_gateway_rebound"] is not None else "N/A", "Core − GW", ""),
            ]),
            unsafe_allow_html=True,
        )
        for cw in comp_res["warnings"]:
            st.warning(cw)
        st.dataframe(comp_res["zone_compare_df"], width="stretch", hide_index=True)

    st.markdown('<div class="sub-hdr">Nilsson Power Model — Literature Range (n ∈ [3.6, 4.5])</div>', unsafe_allow_html=True)
    nilsson_info: dict | None = None
    speed_basis = st.radio("Speed basis", ["V50 / Mean speed", "V85 proxy"], horizontal=True)
    if base_diag["has_data"]:
        vb = base_diag["overall_vmean"] if speed_basis.startswith("V50") else base_diag["overall_v85"]
        use_comp_after = bool(comp_res and comp_res.get("available") and st.checkbox("Use comparison OBSERVED CSV as V_after", value=True))
        if use_comp_after:
            cd = engine.compute_speed_diagnostics(comp_df)
            va = cd["overall_vmean"] if speed_basis.startswith("V50") else cd["overall_v85"]
            mode_label = f"OBSERVED {primary_label} vs {comp_label}"
        else:
            va = float(st.number_input("Target V_after (km/h) — scenario, not observed", min_value=10.0, max_value=140.0, value=max(20.0, round(vb * 0.85, 1)), step=1.0))
            mode_label = "Target scenario (not observed post-treatment)"
        n_est = engine.estimate_nilsson_range(vb, va)
        n_est["available"], n_est["mode_label"] = True, mode_label
        nilsson_info = n_est
        st.markdown(
            ledger([
                ("V_before -> V_after", f"{vb:.1f} -> {va:.1f}", f"{n_est['speed_change_pct']:+.1f}%", ""),
                ("n = 3.6", f"{(n_est['ratio_n_3_6'] - 1) * 100:+.1f}%", "lower rural", "val-green"),
                ("n = 4.1 (Elvik 2009)", f"{n_est['change_pct_elvik_4_1']:+.1f}%", "rural best est.", "val-green"),
                ("n = 4.5", f"{(n_est['ratio_n_4_5'] - 1) * 100:+.1f}%", "upper rural", "val-amber"),
            ]),
            unsafe_allow_html=True,
        )
        st.caption(f"{mode_label}. Fatalities_after / Fatalities_before ≈ (V_after / V_before)^n.")
    else:
        st.markdown('<div class="note-empty">Load OBSERVED timings in Tab 1 (or sidebar CSV) to evaluate Nilsson Power Model from site speeds.</div>', unsafe_allow_html=True)

    pdf_bytes = report.build_pdf_brief(
        corridor_meta=corridor_ctx,
        diagnostics=base_diag,
        screened_df=screened_df,
        sor_summary=sor_summary,
        optimizer_result=optimizer_result,
        nilsson_info=nilsson_info,
        morth_df=morth_df,
        morth_2023_2024_df=morth_2023_2024_df,
        dsr_boq_df=dsr_boq_df,
        dsr_boq_summary=dsr_boq_summary,
        abstract_cost=abstract_cost,
        signoff={
            "name": st.session_state["signoff_name"],
            "designation": st.session_state["signoff_designation"],
            "verified": st.session_state["signoff_verified"],
            "override_note": st.session_state["signoff_override_note"],
        },
        photos=st.session_state["uploaded_photos"],
    )
    if not st.session_state["uploaded_photos"]:
        st.info("Attach a site photograph before exporting the report.")
    st.download_button(
        disabled=not st.session_state["uploaded_photos"],
        label=f"Export A4 Engineering PDF Brief ({len(pdf_bytes):,} bytes)",
        data=pdf_bytes,
        file_name=f"SPEEDWISE_Brief_{_slug(location_name or road_class)}.pdf",
        mime="application/pdf",
        type="primary",
    )

    st.markdown(f'<div class="sub-hdr">Pedestrian Fatality Risk vs. Impact Speed — Rosén &amp; Sander (2009) {tag("SOURCED")}</div>', unsafe_allow_html=True)
    xs = np.linspace(10, 110, 101)
    ys = [engine.who_rosen_sander_fatality_prob(float(v)) * 100.0 for v in xs]
    wfig = go.Figure()
    wfig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", name="Rosén & Sander (2009)", line=dict(color="#0F223D", width=2.5)))
    for ref_v, ref_col, ax_off, ay_off in ((30, "#065F46", -10, -38), (50, "#92400E", -26, -42)):
        rp = engine.who_rosen_sander_fatality_prob(ref_v) * 100.0
        wfig.add_trace(go.Scatter(x=[ref_v], y=[rp], mode="markers", name=f"{ref_v} km/h ({rp:.1f}%)", marker=dict(size=8, color=ref_col, symbol="diamond")))
        wfig.add_annotation(
            x=ref_v, y=rp, text=f"{ref_v} km/h: {rp:.1f}%", showarrow=True, arrowhead=2, arrowcolor=ref_col,
            ax=ax_off, ay=ay_off, font=dict(size=10, color=ref_col),
            bgcolor="#FFFFFF", bordercolor=ref_col, borderwidth=1, borderpad=2,
        )
    if base_diag["has_data"]:
        for _, zr in base_diag["zone_summary"].iterrows():
            zp = engine.who_rosen_sander_fatality_prob(float(zr["v85"])) * 100.0
            wfig.add_trace(go.Scatter(x=[zr["v85"]], y=[zp], mode="markers", name=f"{zr['zone']} V85 ({zr['v85']:.1f})", marker=dict(size=10, color="#991B1B")))
            wfig.add_annotation(
                x=zr["v85"], y=zp, text=f"{zr['zone']}: {zr['v85']:.1f}", showarrow=True, arrowhead=2, arrowcolor="#991B1B",
                ax=34, ay=-26, font=dict(size=10, color="#991B1B"), bgcolor="#FFFFFF", bordercolor="#991B1B", borderwidth=1, borderpad=2,
            )
    wfig.update_layout(
        xaxis_title="Impact Speed (km/h)",
        yaxis_title="Fatality Probability (%)",
        yaxis_range=[0, 102],
        template="plotly_white",
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(color="#111827", size=11),
        height=395,
        legend=dict(orientation="h", yanchor="top", y=-0.27, xanchor="center", x=0.5),
        margin=dict(l=55, r=25, t=22, b=102),
    )
    st.plotly_chart(wfig, width="stretch")
    st.caption("P(v) = 1 / (1 + exp(6.9 − 0.090·v)), DOI: 10.1016/j.aap.2009.02.002 (German passenger cars; Indian mixed-traffic risk may be higher).")

    st.markdown('<div class="sub-hdr">Failure-Mode Matrix (Night / Rain / Rural)</div>', unsafe_allow_html=True)
    fm_rows = "".join(
        f"<tr><td><strong>{html.escape(i['condition'])}</strong></td><td>{html.escape(i['failure'])}</td><td>{html.escape(i['mitigation'])}</td></tr>"
        for i in engine.FAILURE_MODE_MATRIX
    )
    st.markdown(
        f'<table class="spec"><thead><tr><th style="width:15%;">Condition</th><th style="width:42.5%;">Failure / Degradation</th><th style="width:42.5%;">Mitigation</th></tr></thead><tbody>{fm_rows}</tbody></table>',
        unsafe_allow_html=True,
    )

    if not morth_2023_2024_df.empty:
        st.markdown(f'<div class="sub-hdr">MoRTH Road Accidents in India — 2023 vs 2024 {tag("SOURCED")} {tag("DERIVED")}</div>', unsafe_allow_html=True)
        m_idx = morth_2023_2024_df.set_index("metric")

        def _mv(metric_name: str, decimals: int = 0) -> str:
            if metric_name not in m_idx.index or pd.isna(m_idx.loc[metric_name, "value_2024"]):
                return "—"
            return engine.format_indian_number(float(m_idx.loc[metric_name, "value_2024"]), decimals=decimals)

        st.markdown(
            ledger([
                ("2024 Crashes", _mv("Total Road Accidents"), "Table 1.1", ""),
                ("2024 Deaths", _mv("Total Fatalities (Persons Killed)"), "Table 1.1", "val-red"),
                ("Severity", _mv("Crash Severity (Deaths per 100 Accidents)", 1), "deaths/100", "val-amber"),
                ("NH Deaths", f"{_mv('National Highways (+ Expressways) Fatalities')} ({_mv('National Highways Share of Fatalities', 1)}%)", "incl. expr.", ""),
                ("Over-Speeding", f"{_mv('Over-Speeding Share of Fatalities', 1)}%", "2024", "val-red"),
                ("Rural", f"{_mv('Rural / Non-Urban Share of Fatalities', 1)}%", "2024", "val-amber"),
                ("2W / Ped / 18-45", f"{_mv('Two-Wheeler Share of Fatalities', 1)}% / {_mv('Pedestrian Share of Fatalities', 1)}% / {_mv('Ages 18-45 Share of Fatalities', 1)}%", "2024 shares", ""),
            ]),
            unsafe_allow_html=True,
        )
        with st.expander("Full 13-row MoRTH 2023–2024 table, verification_status & official PDFs"):
            st.dataframe(
                morth_2023_2024_df[["metric", "unit", "value_2023", "value_2024", "verification_status", "source_url"]],
                width="stretch", hide_index=True,
                column_config={"source_url": st.column_config.LinkColumn("Source", display_text="morth.gov.in")},
            )
            if not official_refs_df.empty:
                st.caption("Official MoRTH PDF links verified on morth.gov.in (note: 2025 edition published 11.12.2026 is available for future update):")
                st.dataframe(
                    official_refs_df[official_refs_df["category"].isin(["MoRTH Report PDF", "Policy Circular"])],
                    width="stretch",
                    hide_index=True,
                    column_config={"source_url": st.column_config.LinkColumn("PDF / Portal", display_text="Open")},
                )

cit_html = "<br>".join(f"<strong>{html.escape(n)}:</strong> {html.escape(r)}" for n, r in engine.CITATION_LIST)
st.markdown(f'<div class="footer-refs"><strong>References (Rule 01):</strong><br>{cit_html}</div>', unsafe_allow_html=True)
