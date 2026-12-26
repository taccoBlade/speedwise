"""Unit tests for SPEEDWISE deterministic math, validation, screening & PDF export.

TEST-ONLY NOTE: Tiny inline numeric arrays below exist strictly inside pytest assertions
to verify formulas and guardrails. They are NEVER saved to data/ or loaded by app.py.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import engine
import report


def test_shipped_data_has_no_synthetic_records() -> None:
    """Guardrail: zero observed CSVs and zero pre-filled SoR prices shipped."""
    assert engine.discover_observed_csvs() == []
    tpl = pd.read_csv(engine.OBSERVED_DIR / engine.TEMPLATE_CSV_NAME)
    assert len(tpl) == 0

    sor = engine.load_sor_rates()
    assert len(sor) == 9
    assert sor["capital_inr"].isna().all()
    assert sor["annual_om_inr"].isna().all()
    assert (sor["verified_flag"] == False).all()  # noqa: E712
    _, summary = engine.validate_sor_rates(sor)
    assert summary["verified_rows"] == 0

    morth = engine.load_morth_baseline()
    assert len(morth) == 0

    treatments = engine.load_treatments()
    assert len(treatments) == 9
    assert (treatments["provenance"] == "SOURCED").all()


def test_trap_speed_bounds_and_short_trap_warning() -> None:
    # 50 m in 2.5 s = 72.0 km/h; ±0.2 s -> 66.67..78.26 km/h
    res = engine.compute_trap_speed(50.0, 2.5)
    assert math.isclose(res["speed_kmh"], 72.0, abs_tol=0.01)
    assert math.isclose(res["v_low_kmh"], (50.0 / 2.7) * 3.6, abs_tol=0.02)
    assert math.isclose(res["v_high_kmh"], (50.0 / 2.3) * 3.6, abs_tol=0.02)
    assert res["trap_too_short"] is False
    assert res["error_pct"] is not None and res["error_pct"] > 0

    # 30 m at > 70 km/h must trigger short-trap warning
    short_res = engine.compute_trap_speed(30.0, 1.4)  # 77.14 km/h
    assert short_res["speed_kmh"] > 70.0
    assert short_res["trap_too_short"] is True
    assert "50 m+" in short_res["trap_warning"]

    # dt <= 0.2 s must return unbounded upper bound cleanly without division by zero
    tiny_res = engine.compute_trap_speed(30.0, 0.2)
    assert tiny_res["v_high_kmh"] is None
    assert tiny_res["error_pct"] is None
    assert tiny_res["high_uncertainty_dt"] is True

    with pytest.raises(ValueError):
        engine.compute_trap_speed(0.0, 2.0)
    with pytest.raises(ValueError):
        engine.compute_trap_speed(30.0, -1.0)


def test_lamm_gateway_decay_and_inter_class_gap() -> None:
    # Inline numeric rows strictly for formula verification
    raw = pd.DataFrame([
        # Upstream Car/SUV (~85 km/h: 50 m / 2.12 s)
        {"stretch_name": "T", "road_class": "NH", "zone": "Upstream", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 2.12, "light_weather": "Day/Clear", "vantage": "Overbridge/Elevated"},
        # Gateway Car/SUV (~54 km/h: 50 m / 3.33 s) -> Lamm Poor (>20 drop)
        {"stretch_name": "T", "road_class": "NH", "zone": "Gateway", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 3.33, "light_weather": "Day/Clear", "vantage": "Overbridge/Elevated"},
        # Settlement Core Car/SUV (~70 km/h: 50 m / 2.57 s) -> Rebound > +10 km/h
        {"stretch_name": "T", "road_class": "NH", "zone": "Settlement Core", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 2.57, "light_weather": "Night/Glare", "vantage": "Overbridge/Elevated"},
        # Settlement Core 2W (~36 km/h: 50 m / 5.0 s)
        {"stretch_name": "T", "road_class": "NH", "zone": "Settlement Core", "direction": "Approach", "vehicle_class": "2W", "trap_length_m": 50, "delta_t_s": 5.0, "light_weather": "Day/Clear", "vantage": "Overbridge/Elevated"},
    ])
    cleaned, errs, _, _ = engine.validate_observed_df(raw)
    assert errs == []
    diag = engine.compute_speed_diagnostics(cleaned)
    assert diag["has_data"] is True
    assert diag["overall_n"] == 4
    # Lamm transition Upstream -> Gateway should be Poor (>20 km/h)
    up_gw = diag["lamm_transitions"][0]
    assert up_gw["from_zone"] == "Upstream" and up_gw["to_zone"] == "Gateway"
    assert up_gw["abs_delta_v85"] > 20.0
    assert up_gw["rating"] == "Poor"
    # Gateway decay rebound flag (Core > Gateway + 10)
    assert diag["gateway_decay"]["available"] is True
    assert diag["gateway_decay"]["rebound_flag"] is True
    # Inter-class gap present
    assert diag["inter_class_gap"]["available"] is True
    assert diag["inter_class_gap"]["gap_kmh"] > 0
    # Night > 25%? 1/4 = 25.0% exact, low sample warning must fire (n < 30)
    assert any("Low sample size" in w for w in diag["honesty_warnings"])


def test_inter_class_gap_insufficient_and_single_zone_skip() -> None:
    raw = pd.DataFrame([
        {"stretch_name": "T", "road_class": "ODR", "zone": "Gateway", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 3.0, "light_weather": "Night/Glare", "vantage": "Footpath/Setback"},
    ])
    cleaned, errs, _, _ = engine.validate_observed_df(raw)
    assert errs == []
    diag = engine.compute_speed_diagnostics(cleaned)
    assert diag["lamm_transitions"] == []
    assert diag["gateway_decay"]["available"] is False
    assert diag["inter_class_gap"]["available"] is False
    assert "INSUFFICIENT DATA" in diag["inter_class_gap"]["status_message"]
    assert any("Only 1 corridor zone" in w for w in diag["honesty_warnings"])
    assert any("Night/Glare" in w for w in diag["honesty_warnings"])


def test_red_card_flips_across_corridor_contexts() -> None:
    treatments = engine.load_treatments()

    # NH high-HGV unlit poor-drainage curved narrow carriageway
    ctx_nh = {
        "road_class": "NH",
        "hgv_pct": 28.0,
        "approach_v85": 80.0,
        "lighting_present": False,
        "cross_drainage_ok": False,
        "unpaved_shoulder_bypass": True,
        "surface_wet_monsoon": True,
        "school_ped_demand": "High",
        "approach_on_curve": True,
        "carriageway_width_ok_7m": False,
        "grid_power_available": False,
        "speed_source_mode": "CONTEXT_ESTIMATE",
    }
    s_nh = engine.screen_treatments(treatments, ctx_nh).set_index("treatment_id")
    assert s_nh.loc["T1", "status"] == "RED CARD"
    assert s_nh.loc["T2", "status"] == "RED CARD"
    assert s_nh.loc["T3", "status"] == "RED CARD"
    assert s_nh.loc["T7", "status"] == "RED CARD"
    assert s_nh.loc["T8", "status"] == "RED CARD"
    assert s_nh.loc["T5", "status"] == "ELIGIBLE"

    # PMGSY school road, low HGV, lit, good drainage, straight approach, >=7m
    ctx_pmgsy = {
        "road_class": "PMGSY",
        "hgv_pct": 5.0,
        "approach_v85": 50.0,
        "lighting_present": True,
        "cross_drainage_ok": True,
        "unpaved_shoulder_bypass": False,
        "surface_wet_monsoon": False,
        "school_ped_demand": "High",
        "approach_on_curve": False,
        "carriageway_width_ok_7m": True,
        "grid_power_available": True,
        "speed_source_mode": "CONTEXT_ESTIMATE",
    }
    s_pmgsy = engine.screen_treatments(treatments, ctx_pmgsy).set_index("treatment_id")
    assert s_pmgsy.loc["T2", "status"] == "ELIGIBLE"
    assert s_pmgsy.loc["T3", "status"] == "ELIGIBLE"
    assert s_pmgsy.loc["T7", "status"] == "CONDITIONAL"  # high school noise caution
    assert s_pmgsy.loc["T8", "status"] == "ELIGIBLE"


def test_optimizer_honesty_gate_and_budget_cap() -> None:
    treatments = engine.load_treatments()
    screened = engine.screen_treatments(
        treatments,
        {
            "road_class": "NH", "hgv_pct": 25.0, "approach_v85": 78.0,
            "lighting_present": False, "cross_drainage_ok": True,
            "unpaved_shoulder_bypass": False, "surface_wet_monsoon": False,
            "school_ped_demand": "Moderate", "approach_on_curve": False,
            "carriageway_width_ok_7m": True, "grid_power_available": True,
        },
    )

    # 1) Unverified shipped template must refuse tender totals
    sor_blank = engine.load_sor_rates()
    v_sor_blank, _ = engine.validate_sor_rates(sor_blank)
    opt_blank = engine.optimize_packages(screened, v_sor_blank, budget_cap_inr=500000, has_observed_speeds=True)
    for pkg in opt_blank["packages"]:
        assert pkg["pricing_complete"] is False
        assert pkg["capital_total_inr"] is None
        assert "priced from verified SoR" in pkg["status_message"]
        # RED CARD items (T1, T2, T3) must never appear
        for veto_id in opt_blank["vetoed_ids"]:
            assert veto_id not in pkg["treatment_ids"]

    # 2) Verified flag without source_doc must stay PENDING_VERIFICATION
    sor_fake_flag = sor_blank.copy()
    sor_fake_flag.loc[sor_fake_flag["treatment_id"] == "T5", ["capital_inr", "annual_om_inr", "verified_flag"]] = [10000, 1000, True]
    v_fake, fake_sum = engine.validate_sor_rates(sor_fake_flag)
    assert fake_sum["verified_rows"] == 0
    assert v_fake.loc[v_fake["treatment_id"] == "T5", "source_status"].iloc[0] == "PENDING_VERIFICATION"

    # 3) Fully verified inline rates (strictly in-memory for test) must compute exact lifecycle & enforce cap
    sor_ok = sor_blank.copy()
    for tid, cap, om, ry, rc in [
        ("T4", 60000, 8000, 2, 40000),
        ("T5", 40000, 4000, 7, 40000),
        ("T6", 50000, 5000, 4, 30000),
        ("T7", 70000, 6000, 5, 50000),
        ("T8", 120000, 10000, 10, 120000),
        ("T9", 200000, 18000, 6, 150000),
    ]:
        mask = sor_ok["treatment_id"] == tid
        sor_ok.loc[mask, ["capital_inr", "annual_om_inr", "replacement_years", "replacement_inr", "source_doc", "source_page_or_item", "effective_date", "verified_flag"]] = [
            cap, om, ry, rc, "TEST_UNIT_ONLY", "p.1", "2026-01-01", True
        ]
    v_ok, ok_sum = engine.validate_sor_rates(sor_ok)
    assert ok_sum["verified_rows"] == 6
    opt_ok = engine.optimize_packages(screened, v_ok, budget_cap_inr=120000, has_observed_speeds=True)
    min_pkg = next(p for p in opt_ok["packages"] if p["package"] == "Minimum Viable")
    assert min_pkg["pricing_complete"] is True
    assert min_pkg["within_budget"] is True
    assert min_pkg["capital_total_inr"] <= 120000
    assert min_pkg["priority_per_lakh"] is not None
    # Verify exact veto exclusion
    for pkg in opt_ok["packages"]:
        assert "T1" not in pkg["treatment_ids"]
        assert "T2" not in pkg["treatment_ids"]
        assert "T3" not in pkg["treatment_ids"]


def test_lifecycle_cost_math() -> None:
    # Replacement cycle <= 5 yr applies replacement
    lc_short = engine.compute_lifecycle_cost(100000, 10000, replacement_years=4, replacement_inr=40000)
    assert lc_short["replacement_applied"] is True
    assert lc_short["lifecycle_total_inr"] == 190000.0  # 100k + 50k + 40k

    # Replacement cycle > 5 yr omits replacement
    lc_long = engine.compute_lifecycle_cost(100000, 10000, replacement_years=8, replacement_inr=40000)
    assert lc_long["replacement_applied"] is False
    assert lc_long["lifecycle_total_inr"] == 150000.0


def test_nilsson_and_rosen_sander_math() -> None:
    est = engine.estimate_nilsson_range(80.0, 64.0)  # 0.8 ratio
    assert math.isclose(est["ratio_n_3_6"], 0.8 ** 3.6, abs_tol=1e-4)
    assert math.isclose(est["ratio_n_4_0"], 0.8 ** 4.0, abs_tol=1e-4)
    assert math.isclose(est["ratio_n_4_1"], 0.8 ** 4.1, abs_tol=1e-4)
    assert math.isclose(est["ratio_n_4_5"], 0.8 ** 4.5, abs_tol=1e-4)
    assert est["change_pct_min"] < est["change_pct_max"] < 0

    # Increase case
    inc = engine.estimate_nilsson_range(50.0, 60.0)
    assert inc["change_pct_min"] > 0 and inc["change_pct_max"] > inc["change_pct_min"]

    # Rosén & Sander (2009) sanity checks
    p30 = engine.who_rosen_sander_fatality_prob(30.0)
    p50 = engine.who_rosen_sander_fatality_prob(50.0)
    assert 0.01 < p30 < 0.02
    assert 0.08 < p50 < 0.09


def test_csv_validator_rejects_malformed_and_flags_outliers() -> None:
    # Missing required columns
    bad_cols = pd.DataFrame([{"foo": 1}])
    cleaned, errs, _, _ = engine.validate_observed_df(bad_cols)
    assert cleaned.empty and errs

    # Empty (headers only)
    empty_df = pd.DataFrame(columns=engine.REQUIRED_OBSERVED_COLS)
    cleaned2, errs2, _, _ = engine.validate_observed_df(empty_df)
    assert cleaned2.empty and any("0 observed rows" in e for e in errs2)

    # Mix of invalid row and outlier (>180 km/h) which must be retained & flagged
    mixed = pd.DataFrame([
        {"stretch_name": "X", "road_class": "NH", "zone": "BadZone", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": -2, "light_weather": "Day/Clear", "vantage": "Footpath/Setback"},
        {"stretch_name": "X", "road_class": "NH", "zone": "Upstream", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 0.9, "light_weather": "Day/Clear", "vantage": "Footpath/Setback"},  # 200 km/h outlier
    ])
    cleaned3, errs3, warns3, flagged = engine.validate_observed_df(mixed)
    assert len(errs3) == 1  # invalid row rejected
    assert len(cleaned3) == 1  # outlier retained, NOT deleted
    assert bool(cleaned3.iloc[0]["outlier_flag"]) is True
    assert flagged >= 1
    assert any("retained for review" in w for w in warns3)


def test_pdf_export_empty_and_populated() -> None:
    treatments = engine.load_treatments()
    sor_df, sor_sum = engine.validate_sor_rates(engine.load_sor_rates())
    ctx = {
        "location_name": "Test Audit",
        "road_class": "NH",
        "chainage_or_gps": "km 0+000",
        "hgv_pct": 20.0,
        "approach_v85": None,
        "lighting_present": False,
        "cross_drainage_ok": True,
        "unpaved_shoulder_bypass": True,
        "surface_wet_monsoon": False,
        "school_ped_demand": "Moderate",
        "speed_source_mode": "NO_SPEED_DATA",
    }
    screened = engine.screen_treatments(treatments, ctx)
    opt = engine.optimize_packages(screened, sor_df, budget_cap_inr=500000)

    # Empty state PDF
    pdf_empty = report.build_pdf_brief(
        corridor_meta=ctx,
        diagnostics=engine.compute_speed_diagnostics(pd.DataFrame()),
        screened_df=screened,
        sor_summary=sor_sum,
        optimizer_result=opt,
        nilsson_info=None,
        morth_df=engine.load_morth_baseline(),
    )
    assert pdf_empty.startswith(b"%PDF-") and len(pdf_empty) > 1500

    # Populated state PDF from inline unit-test rows
    sample = pd.DataFrame([
        {"stretch_name": "T", "road_class": "NH", "zone": "Upstream", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 2.2, "light_weather": "Day/Clear", "vantage": "Overbridge/Elevated"},
        {"stretch_name": "T", "road_class": "NH", "zone": "Gateway", "direction": "Approach", "vehicle_class": "2W", "trap_length_m": 50, "delta_t_s": 3.5, "light_weather": "Night/Glare", "vantage": "Overbridge/Elevated"},
    ])
    cleaned, _, _, _ = engine.validate_observed_df(sample)
    diag = engine.compute_speed_diagnostics(cleaned)
    nil = engine.estimate_nilsson_range(diag["overall_v85"], 55.0)
    nil["available"] = True
    nil["mode_label"] = "Unit test target scenario"
    pdf_pop = report.build_pdf_brief(
        corridor_meta={**ctx, "speed_source_mode": "OBSERVED"},
        diagnostics=diag,
        screened_df=screened,
        sor_summary=sor_sum,
        optimizer_result=opt,
        nilsson_info=nil,
        morth_df=engine.load_morth_baseline(),
        signoff={"name": "A. Engineer", "designation": "Assistant Engineer", "verified": True, "override_note": "None"},
    )
    assert pdf_pop.startswith(b"%PDF-") and len(pdf_pop) > 1800


def test_cpwd_dsr_and_morth_2023_2024_integration() -> None:
    # 1) CPWD DSR CSV loads cleanly (18 real items + 2 NON_DSR_MARKET_RATE placeholders)
    dsr_raw = engine.load_cpwd_dsr_rates(include_non_dsr_placeholders=False)
    assert len(dsr_raw) == 18
    assert (dsr_raw["rate_inr"] > 0).all()
    assert dsr_raw["item_code"].ne("").all()
    assert dsr_raw["source_url"].str.startswith("https://").all()
    assert (dsr_raw["annual_om_inr_status"] == "NOT_IN_DSR_ENTER_VERIFIED_ESTIMATE").all()
    assert (dsr_raw["replacement_years_status"] == "NOT_IN_DSR_ENTER_VERIFIED_ESTIMATE").all()

    dsr_full = engine.load_cpwd_dsr_rates(include_non_dsr_placeholders=True)
    assert len(dsr_full) == 20
    non_dsr = dsr_full[dsr_full["item_code"] == "NON_DSR_MARKET_RATE"]
    assert len(non_dsr) == 2
    assert non_dsr["rate_inr"].isna().all()  # never invent ₹ rates

    # 2) Default qty=0 state
    boq0, sum0 = engine.compute_dsr_boq(dsr_full, cost_index=1.15, budget_cap_inr=500000)
    assert sum0["active_items"] == 0
    assert sum0["capital_total_inr"] == 0.0
    assert sum0["lifecycle_5yr_inr"] is None

    # 3) Cost Index scaling + O&M TBD gate
    edited = dsr_full.copy()
    edited.loc[edited["item_code"] == "16.62", "qty"] = 100.0  # 747.80 * 1.10 * 100 = 82,258.00
    edited.loc[edited["item_code"] == "16.59.2", "qty"] = 2.0  # 5559.75 * 1.10 * 2 = 12,231.45
    boq_tbd, sum_tbd = engine.compute_dsr_boq(edited, cost_index=1.10, budget_cap_inr=200000, vetoed_ids=["T1", "T2", "T3"])
    assert math.isclose(sum_tbd["capital_total_inr"], 82258.0 + 12231.45, abs_tol=0.05)
    assert sum_tbd["lifecycle_5yr_inr"] is None
    assert "Capital Only — O&M TBD" in sum_tbd["lifecycle_status"]
    assert sum_tbd["within_budget"] is True

    # 4) Once O&M + replacement entered for active items, 5-yr lifecycle computes cleanly
    edited.loc[edited["item_code"] == "16.62", ["annual_om_inr", "replacement_years", "replacement_inr"]] = [50.0, 3.0, 400.0]
    edited.loc[edited["item_code"] == "16.59.2", ["annual_om_inr", "replacement_years", "replacement_inr"]] = [200.0, 7.0, 5000.0]
    _, sum_lc = engine.compute_dsr_boq(edited, cost_index=1.10, budget_cap_inr=200000)
    # 16.62: 82,258 + 5*(50*100) + (400*100) = 147,258
    # 16.59.2: 12,231.45 + 5*(200*2) + 0 = 14,231.45
    assert sum_lc["lifecycle_5yr_inr"] is not None
    assert math.isclose(sum_lc["lifecycle_5yr_inr"], 147258.0 + 14231.45, abs_tol=0.05)

    # 5) Putting qty > 0 on unquoted NON_DSR_MARKET_RATE flags quote pending (no invented ₹)
    edited_q = dsr_full.copy()
    edited_q.loc[edited_q["item_code"] == "NON_DSR_MARKET_RATE", "qty"] = 1.0
    _, sum_q = engine.compute_dsr_boq(edited_q, cost_index=1.0)
    assert len(sum_q["unquoted_nonzero_items"]) == 2
    assert sum_q["within_budget"] is None

    # 6) Putting qty > 0 on vetoed-only item (16.75 -> T3) flags veto warning
    edited_v = dsr_full.copy()
    edited_v.loc[edited_v["item_code"] == "16.75", "qty"] = 5.0
    _, sum_v = engine.compute_dsr_boq(edited_v, cost_index=1.0, vetoed_ids=["T3"])
    assert len(sum_v["vetoed_selected_items"]) == 1

    # 7) MoRTH 2023-2024 CSV loads cleanly with exact 13 rows & statuses
    morth24 = engine.load_morth_2023_2024()
    assert len(morth24) == 13
    assert set(morth24["verification_status"].unique()) == {
        "SOURCED_CROSSCHECKED_VERIFY_EXACT_TABLE_NO_IN_PDF",
        "DERIVED_FROM_SOURCED",
        "SOURCED_SECONDARY_VERIFY_AGAINST_PDF",
    }
    m_idx = morth24.set_index("metric")
    assert m_idx.loc["Total Road Accidents", "value_2024"] == 487707
    assert m_idx.loc["Total Fatalities (Persons Killed)", "value_2024"] == 177175
    assert math.isclose(m_idx.loc["Over-Speeding Share of Fatalities", "value_2024"], 70.3)
    assert math.isclose(m_idx.loc["Rural / Non-Urban Share of Fatalities", "value_2024"], 70.8)
    assert math.isclose(m_idx.loc["Pedestrian Share of Fatalities", "value_2024"], 20.6)
    assert pd.isna(m_idx.loc["Pedestrian Share of Fatalities", "value_2023"])

    # 8) PDF includes exact item_code citations, Cost Index, and MoRTH 2023-2024 table
    treatments = engine.load_treatments()
    sor_df, sor_sum = engine.validate_sor_rates(engine.load_sor_rates())
    ctx = {
        "location_name": "DSR_MoRTH_Check", "road_class": "NH", "chainage_or_gps": "km 0+000",
        "hgv_pct": 20.0, "approach_v85": None, "lighting_present": False, "cross_drainage_ok": True,
        "unpaved_shoulder_bypass": True, "surface_wet_monsoon": False, "school_ped_demand": "Moderate",
        "speed_source_mode": "NO_SPEED_DATA",
    }
    screened = engine.screen_treatments(treatments, ctx)
    opt = engine.optimize_packages(screened, sor_df, budget_cap_inr=500000)
    pdf_bytes = report.build_pdf_brief(
        corridor_meta=ctx,
        diagnostics=engine.compute_speed_diagnostics(pd.DataFrame()),
        screened_df=screened,
        sor_summary=sor_sum,
        optimizer_result=opt,
        nilsson_info=None,
        morth_df=engine.load_morth_baseline(),
        morth_2023_2024_df=morth24,
        dsr_boq_df=boq_tbd,
        dsr_boq_summary=sum_tbd,
    )
    assert pdf_bytes.startswith(b"%PDF-") and len(pdf_bytes) > 5000
    # ReportLab 5.x streams use ASCII85Decode + FlateDecode ending with `~>endstream`.
    import base64, re, zlib
    raw_text = b""
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, re.S):
        blob = m.group(1).strip()
        if blob.endswith(b"~>"):
            raw_text += zlib.decompress(base64.a85decode(blob, adobe=True))
    assert raw_text, "No decoded PDF content streams found"
    for token in (
        b"16.62",
        b"16.59.2",
        b"Cost Index: 1.10",
        b"4,87,707",
        b"1,77,175",
        b"SOURCED_CROSSCHECKED_VERIFY_EXACT_TABLE_NO_IN_PDF",
        b"DERIVED_FROM_SOURCED",
        b"SOURCED_SECONDARY_VERIFY_AGAINST_PDF",
        b"Capital Only",
    ):
        assert token in raw_text, f"Missing expected PDF token: {token!r}"


def test_pwd_abstract_of_cost_and_schematic_pdf() -> None:
    # Default 0% overheads preserve base capital verbatim
    ac0 = engine.compute_abstract_of_cost(100000.0)
    assert ac0["available"] is True
    assert ac0["grand_total_inr"] == 100000.0

    # User-entered contingencies + centages + GST (test-only inline numbers)
    ac = engine.compute_abstract_of_cost(100000.0, contingency_pct=3.0, centages_pct=2.0, gst_pct=18.0)
    assert ac["contingency_inr"] == 3000.0
    assert ac["centages_inr"] == 2000.0
    assert ac["subtotal_pre_gst_inr"] == 105000.0
    assert ac["gst_inr"] == 18900.0
    assert ac["grand_total_inr"] == 123900.0

    # Unquoted/None base returns unavailable cleanly
    assert engine.compute_abstract_of_cost(None)["available"] is False

    # Invalid percentage raises ValueError
    with pytest.raises(ValueError):
        engine.compute_abstract_of_cost(100000.0, gst_pct=-5.0)

    # Verify PDF renders both Linear Layout strip and Abstract of Cost table
    treatments = engine.load_treatments()
    sor_df, sor_sum = engine.validate_sor_rates(engine.load_sor_rates())
    ctx = {
        "location_name": "PWD_Abstract_Check", "road_class": "NH", "chainage_or_gps": "km 2+000",
        "hgv_pct": 25.0, "approach_v85": 78.0, "lighting_present": False, "cross_drainage_ok": True,
        "unpaved_shoulder_bypass": True, "surface_wet_monsoon": False, "school_ped_demand": "High",
        "speed_source_mode": "CONTEXT_ESTIMATE",
    }
    screened = engine.screen_treatments(treatments, ctx)
    opt = engine.optimize_packages(screened, sor_df, budget_cap_inr=500000)
    dsr = engine.load_cpwd_dsr_rates()
    dsr.loc[dsr["item_code"] == "16.62", "qty"] = 100.0
    boq_df, boq_sum = engine.compute_dsr_boq(dsr, cost_index=1.0, vetoed_ids=["T1", "T2", "T3"])
    pdf_bytes = report.build_pdf_brief(
        corridor_meta=ctx,
        diagnostics=engine.compute_speed_diagnostics(pd.DataFrame()),
        screened_df=screened,
        sor_summary=sor_sum,
        optimizer_result=opt,
        dsr_boq_df=boq_df,
        dsr_boq_summary=boq_sum,
        abstract_cost=engine.compute_abstract_of_cost(boq_sum["capital_total_inr"], 3.0, 2.0, 18.0),
    )
    import base64, re, zlib
    raw_text = b"".join(
        zlib.decompress(base64.a85decode(m.group(1).strip(), adobe=True))
        for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, re.S)
        if m.group(1).strip().endswith(b"~>")
    )
    assert b"Abstract of Cost" in raw_text
    assert b"Grand Sanction Estimate" in raw_text
    assert b"Linear Layout" in raw_text


def test_official_refs_and_irc_clauses() -> None:
    refs = engine.load_official_refs()
    assert len(refs) == 15
    assert refs["reference"].str.contains("Road Accidents in India - 2025").any()
    assert refs["value_or_note"].str.contains("Index = 111").any()
    assert (refs["verification_status"] == "VERIFIED_IN_OFFICIAL_IRC_PDF").sum() == 3

    tx = engine.load_treatments().set_index("treatment_id")
    assert "3.1.1.1" in tx.loc["T1", "clause_note"]
    assert "RW/NH-33037/01/2016/S&R(R)" in tx.loc["T1", "irc_ref"]
    assert "2.4.2" in tx.loc["T2", "clause_note"]
    assert "3.1.3" in tx.loc["T3", "clause_note"]
    assert "2.3.3.4" in tx.loc["T4", "clause_note"]
    assert "16.1" in tx.loc["T4", "clause_note"]
    assert "IRC:67-2012" in tx.loc["T5", "irc_ref"]
    assert "6.9" in tx.loc["T5", "clause_note"]
    assert "5.6" in tx.loc["T6", "clause_note"]
    assert "2.3.3.3" in tx.loc["T7", "clause_note"]
    assert "IRC:103-2022" in tx.loc["T8", "irc_ref"]
    assert "1.2 m" in tx.loc["T8", "clause_note"]
    assert "Type XI" in tx.loc["T5", "clause_note"]
    assert "8.21.1" in tx.loc["T9", "clause_note"]
    assert "Table 3" in tx.loc["T9", "clause_note"]

