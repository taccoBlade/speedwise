"""Stateless FastAPI wrapper over engine.py and report.py for Vercel deployment."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from PIL import Image, ImageOps
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import engine  # noqa: E402
import report  # noqa: E402
import xlsx_export  # noqa: E402

PUBLIC_DIR = REPO_ROOT / "public"
MAX_PHOTOS = 6
MAX_PHOTO_BYTES = 1_500_000  # Per-file limit for direct API clients.

app = FastAPI(title="SPEEDWISE API", version="1.0.0", docs_url="/api/docs", redoc_url=None)


def _clean(obj: Any) -> Any:
    """Convert pandas/numpy scalars, NaN, and Inf into strict RFC-8259 JSON values."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return v if math.isfinite(v) else None
    if isinstance(obj, pd.DataFrame):
        return [_clean(rec) for rec in obj.to_dict(orient="records")]
    if isinstance(obj, pd.Series):
        return _clean(obj.to_dict())
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    try:
        if pd.isna(obj):
            return None
    except (TypeError, ValueError):
        pass
    return obj


def _slug(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "").strip().lower()).strip("_") or "stretch"


def _rows_to_validated_df(rows: list[dict[str, Any]] | None) -> tuple[pd.DataFrame, list[str], list[str], int]:
    if not rows:
        return pd.DataFrame(columns=engine.OBSERVED_EXPORT_COLS), [], [], 0
    return engine.validate_observed_df(pd.DataFrame(rows))


def _diag_payload(diag: dict[str, Any]) -> dict[str, Any]:
    out = dict(diag)
    out["filtered_df"] = _clean(diag["filtered_df"])
    out["zone_summary"] = _clean(diag["zone_summary"])
    return _clean(out)


def _resolve_approach_v85(base_diag: dict[str, Any], ctx: dict[str, Any]) -> tuple[float | None, str, str]:
    if base_diag["has_data"]:
        readings = base_diag["filtered_df"]
        approach = readings[readings["direction"] == "Approach"]
        for zone in ("Upstream", "Gateway"):
            speeds = approach.loc[approach["zone"] == zone, "speed_kmh"]
            if not speeds.empty:
                return round(float(speeds.quantile(0.85)), 2), "OBSERVED", zone
        return None, "NO_SPEED_DATA", ""
    if ctx.get("confirm_estimate") and ctx.get("approach_v85") is not None:
        v = engine._safe_float(ctx.get("approach_v85"))
        if v is not None and 5.0 <= v <= 160.0:
            return v, "CONTEXT_ESTIMATE", "Site estimate"
    return None, "NO_SPEED_DATA", ""


def _build_corridor_ctx(raw: dict[str, Any], approach_v85: float | None, speed_source_mode: str) -> dict[str, Any]:
    return {
        "road_class": str(raw.get("road_class", "NH")).upper(),
        "location_name": str(raw.get("location_name") or "Unspecified").strip() or "Unspecified",
        "chainage_or_gps": str(raw.get("chainage_or_gps") or "Unspecified").strip() or "Unspecified",
        "stretch_name": str(raw.get("stretch_name") or "Unspecified"),
        "boundaries_m": raw.get("boundaries_m") or [],
        "gps_position": str(raw.get("gps_position") or "")[:120],
        "hgv_pct": engine._safe_float(raw.get("hgv_pct")),
        "approach_v85": approach_v85,
        "school_ped_demand": raw.get("school_ped_demand"),
        **{k: raw.get(k) if isinstance(raw.get(k), bool) else None for k in (
            "lighting_present", "cross_drainage_ok", "unpaved_shoulder_bypass", "surface_wet_monsoon",
            "approach_on_curve", "carriageway_width_ok_7m", "grid_power_available",
        )},
        "speed_source_mode": speed_source_mode,
    }


def _dsr_df_from_payload(rows: list[dict[str, Any]] | None) -> pd.DataFrame:
    if not rows:
        return engine.load_cpwd_dsr_rates()
    df = pd.DataFrame(rows)
    for col in ("rate_inr", "qty", "annual_om_inr", "replacement_years", "replacement_inr"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = 0.0 if col == "qty" else np.nan
    if "qty" in df.columns:
        df["qty"] = df["qty"].fillna(0.0)
    if "mapped_treatments" not in df.columns and "item_code" in df.columns:
        df["mapped_treatments"] = df["item_code"].astype(str).str.strip().map(lambda c: engine.DSR_TREATMENT_MAP.get(c, ""))
    if "is_non_dsr" not in df.columns and "item_code" in df.columns:
        df["is_non_dsr"] = df["item_code"].astype(str).str.strip().eq("NON_DSR_MARKET_RATE")
    return df


def _sor_df_from_payload(rows: list[dict[str, Any]] | None) -> pd.DataFrame:
    if not rows:
        return engine.load_sor_rates()
    df = pd.DataFrame(rows)
    for col in ("capital_inr", "annual_om_inr", "replacement_years", "replacement_inr"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if "verified_flag" in df.columns:
        df["verified_flag"] = df["verified_flag"].apply(engine._parse_bool)
    return df


def _safe_float_or(val: Any, default: float) -> float:
    out = engine._safe_float(val)
    return default if out is None else out


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "synthetic_rows": 0}


@app.get("/api/bootstrap")
def bootstrap() -> JSONResponse:
    template_path = engine.OBSERVED_DIR / engine.TEMPLATE_CSV_NAME
    template_csv = template_path.read_text(encoding="utf-8") if template_path.exists() else ""
    dsr_df = engine.load_cpwd_dsr_rates()
    dsr_base_rates = {
        str(r["item_code"]): float(r["rate_inr"])
        for _, r in engine.load_cpwd_dsr_rates(include_non_dsr_placeholders=False).iterrows()
        if pd.notna(r["rate_inr"])
    }
    return JSONResponse(
        _clean(
            {
                "constants": {
                    "road_classes": engine.ROAD_CLASSES,
                    "zones": engine.ZONES,
                    "directions": engine.DIRECTIONS,
                    "vehicle_classes": engine.VEHICLE_CLASSES,
                    "light_weather_options": engine.LIGHT_WEATHER_OPTIONS,
                    "vantages": engine.VANTAGES,
                    "demand_levels": engine.DEMAND_LEVELS,
                    "min_recommended_n": engine.MIN_RECOMMENDED_N,
                    "reaction_time_err_s": engine.REACTION_TIME_ERR_S,
                    "short_trap_threshold_m": engine.SHORT_TRAP_THRESHOLD_M,
                    "short_trap_speed_limit_kmh": engine.SHORT_TRAP_SPEED_LIMIT_KMH,
                },
                "treatments": engine.load_treatments(),
                "cpwd_dsr": dsr_df,
                "dsr_base_rates": dsr_base_rates,
                "dsr_treatment_map": engine.DSR_TREATMENT_MAP,
                "sor_template": engine.load_sor_rates(),
                "morth_2023_2024": engine.load_morth_2023_2024(),
                "official_refs": engine.load_official_refs(),
                "failure_modes": engine.FAILURE_MODE_MATRIX,
                "citations": [{"name": n, "ref": r} for n, r in engine.CITATION_LIST],
                "template_csv": template_csv,
                "discovered_csvs": [p.name for p in engine.discover_observed_csvs()],
            }
        )
    )


@app.post("/api/trap-speed")
async def trap_speed(request: Request) -> JSONResponse:
    body = await request.json()
    try:
        res = engine.compute_trap_speed(
            trap_length_m=float(body["trap_length_m"]),
            delta_t_s=float(body["delta_t_s"]),
            err_s=float(body.get("err_s", engine.REACTION_TIME_ERR_S)),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(_clean(res))


def _read_spreadsheet(raw: bytes, filename: str | None, *, dtype_str: bool = False) -> pd.DataFrame:
    name = (filename or "").lower()
    if name.endswith(".xlsx") or raw.startswith(b"PK\x03\x04"):
        rows = xlsx_export.read_xlsx_rows(raw)
        return pd.DataFrame(rows, dtype=str).fillna("") if dtype_str else pd.DataFrame(rows)
    if dtype_str:
        return pd.read_csv(io.BytesIO(raw), dtype=str).fillna("")
    return pd.read_csv(io.BytesIO(raw))


@app.get("/api/kolkata-sample")
def kolkata_sample() -> JSONResponse:
    """Serve the attributed Zenodo 11235335 real Kolkata GNSS dataset (CC BY 4.0)."""
    csv_path = engine.SOURCED_DIR / "kolkata_webel_more_zenodo_11235335.csv"
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="Kolkata sample dataset not found.")
    df = pd.read_csv(csv_path)
    cleaned, errors, warnings, flagged = engine.validate_observed_df(df)
    return JSONResponse(
        _clean(
            {
                "filename": "kolkata_webel_more_zenodo_11235335.csv",
                "title": "Kolkata — Webel More Arterial (Zenodo 11235335, CC BY 4.0)",
                "source_doi_url": "https://doi.org/10.5281/zenodo.11235335",
                "source_repo_url": "https://github.com/aceacedey/Kolkata_Data_PMC_paper_TrafficCountEstimationUsingCrowdSourcedTrajectory",
                "location_name": "Webel More, Salt Lake Sector V, Kolkata",
                "stretch_name": "Webel More Arterial Approach, Salt Lake Sector V, Kolkata",
                "road_class": "NH",
                "pin": {"lat": 22.57264, "lon": 88.43093, "accuracy": 10},
                "boundaries_m": [0, 50, 100, 150, 200],
                "rows": cleaned,
                "errors": errors,
                "warnings": warnings,
                "flagged_count": flagged,
            }
        )
    )


@app.post("/api/validate-csv")
async def validate_csv(file: UploadFile = File(...)) -> JSONResponse:
    raw = await file.read()
    if len(raw) > 4_000_000:
        raise HTTPException(status_code=413, detail="Spreadsheet exceeds 4 MB upload limit.")
    try:
        df = _read_spreadsheet(raw, file.filename, dtype_str=False)
    except Exception as exc:
        return JSONResponse({"filename": file.filename, "rows": [], "errors": [f"Spreadsheet parse error: {exc}"], "warnings": [], "flagged_count": 0})
    cleaned, errors, warnings, flagged = engine.validate_observed_df(df)
    return JSONResponse(
        _clean(
            {
                "filename": file.filename or "upload.xlsx",
                "rows": cleaned,
                "errors": errors,
                "warnings": warnings,
                "flagged_count": flagged,
            }
        )
    )


@app.post("/api/parse-sor-csv")
async def parse_sor_csv(file: UploadFile = File(...)) -> JSONResponse:
    raw = await file.read()
    if len(raw) > 2_000_000:
        raise HTTPException(status_code=413, detail="Rate schedule exceeds 2 MB upload limit.")
    try:
        up_df = _read_spreadsheet(raw, file.filename, dtype_str=True).fillna("")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read rate schedule: {exc}") from exc

    if "item_code" in up_df.columns and "rate_inr" in up_df.columns:
        up_df["rate_inr"] = pd.to_numeric(up_df["rate_inr"], errors="coerce")
        up_df["mapped_treatments"] = up_df["item_code"].astype(str).str.strip().map(lambda c: engine.DSR_TREATMENT_MAP.get(c, ""))
        up_df["is_non_dsr"] = up_df["item_code"].astype(str).str.strip().eq("NON_DSR_MARKET_RATE")
        up_df["qty"] = pd.to_numeric(up_df["qty"], errors="coerce").fillna(0.0) if "qty" in up_df.columns else 0.0
        for col in ("annual_om_inr", "replacement_years", "replacement_inr"):
            up_df[col] = pd.to_numeric(up_df[col], errors="coerce") if col in up_df.columns else np.nan
        return JSONResponse(_clean({"kind": "dsr", "filename": file.filename, "rows": up_df}))

    if "treatment_id" in up_df.columns:
        for col in ("capital_inr", "annual_om_inr", "replacement_years", "replacement_inr"):
            if col in up_df.columns:
                up_df[col] = pd.to_numeric(up_df[col], errors="coerce")
        if "verified_flag" in up_df.columns:
            up_df["verified_flag"] = up_df["verified_flag"].apply(engine._parse_bool)
        return JSONResponse(_clean({"kind": "sor_template", "filename": file.filename, "rows": up_df}))

    raise HTTPException(
        status_code=400,
        detail="Unrecognized SoR CSV schema. Expected either (item_code, rate_inr) or (treatment_id, capital_inr).",
    )


@app.post("/api/diagnostics")
async def diagnostics(request: Request) -> JSONResponse:
    body = await request.json()
    cleaned, errors, warnings, flagged = _rows_to_validated_df(body.get("rows"))
    diag = engine.compute_speed_diagnostics(
        cleaned,
        direction_filter=body.get("direction_filter"),
        class_filter=body.get("class_filter") or None,
    )
    return JSONResponse(
        _clean(
            {
                "diagnostics": _diag_payload(diag),
                "errors": errors,
                "warnings": warnings,
                "flagged_count": flagged,
            }
        )
    )


@app.post("/api/screen")
async def screen(request: Request) -> JSONResponse:
    body = await request.json()
    cleaned, _, _, _ = _rows_to_validated_df(body.get("rows"))
    base_diag = engine.compute_speed_diagnostics(cleaned)
    raw_ctx = body.get("context") or {}
    v85, mode, zone_used = _resolve_approach_v85(base_diag, raw_ctx)
    ctx = _build_corridor_ctx(raw_ctx, v85, mode)
    screened = engine.screen_treatments(engine.load_treatments(), ctx)
    return JSONResponse(
        _clean(
            {
                "screened": screened,
                "speed_source_mode": mode,
                "approach_v85": v85,
                "zone_used": zone_used,
                "sample_n": int(((cleaned["direction"] == "Approach") & (cleaned["zone"] == zone_used)).sum()) if mode == "OBSERVED" else 0,
                "counts": {
                    "red": int((screened["status"] == "RED CARD").sum()),
                    "conditional": int((screened["status"] == "CONDITIONAL").sum()),
                    "eligible": int((screened["status"] == "ELIGIBLE").sum()),
                },
            }
        )
    )


def _budget(body: dict[str, Any]) -> float | None:
    if body.get("budget_cap_inr") is None:
        return None
    amount = engine._safe_float(body["budget_cap_inr"])
    if amount is None or amount < 0:
        raise ValueError("Use a non-negative budget or leave the cap blank.")
    return amount


@app.post("/api/dsr-estimate")
async def dsr_estimate(request: Request) -> JSONResponse:
    body = await request.json()
    try:
        cost_index = float(body.get("cost_index", 1.0))
        budget_cap = _budget(body)
        contingency_pct = float(body.get("contingency_pct", 0.0))
        centages_pct = float(body.get("centages_pct", 0.0))
        gst_pct = float(body.get("gst_pct", 0.0))
        cleaned, _, _, _ = _rows_to_validated_df(body.get("rows"))
        base_diag = engine.compute_speed_diagnostics(cleaned)
        raw_ctx = body.get("context") or {}
        v85, mode, _ = _resolve_approach_v85(base_diag, raw_ctx)
        screened = engine.screen_treatments(engine.load_treatments(), _build_corridor_ctx(raw_ctx, v85, mode))
        vetoed = screened.loc[screened["status"] == "RED CARD", "treatment_id"].tolist()

        dsr_df = _dsr_df_from_payload(body.get("dsr_rows"))
        boq_df, boq_summary = engine.compute_dsr_boq(
            dsr_df, cost_index=cost_index, budget_cap_inr=budget_cap, vetoed_ids=vetoed
        )
        abstract_cost = engine.compute_abstract_of_cost(
            boq_summary["capital_total_inr"],
            contingency_pct=contingency_pct,
            centages_pct=centages_pct,
            gst_pct=gst_pct,
        )
        validated_sor, sor_summary = engine.validate_sor_rates(_sor_df_from_payload(body.get("sor_rows")))
        optimizer = engine.optimize_packages(
            screened, validated_sor, budget_cap_inr=budget_cap, has_observed_speeds=base_diag["has_data"]
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return JSONResponse(
        _clean(
            {
                "boq_rows": boq_df,
                "boq_summary": boq_summary,
                "abstract_cost": abstract_cost,
                "sor_rows": validated_sor,
                "sor_summary": sor_summary,
                "optimizer": optimizer,
            }
        )
    )


def _use_v85_basis(speed_basis: str) -> bool:
    return speed_basis.strip().upper().startswith("V85")


def _impact_estimate(body: dict[str, Any], diag: dict[str, Any], comparison: pd.DataFrame) -> dict[str, Any] | None:
    """Both web and PDF require a real repeat survey or an explicit target."""
    if not diag["has_data"]:
        return None
    use_v85 = _use_v85_basis(str(body.get("speed_basis", "")))
    metric = "overall_v85" if use_v85 else "overall_vmean"
    if body.get("use_comp_after") and not comparison.empty:
        after = engine.compute_speed_diagnostics(comparison)[metric]
        mode = f"OBSERVED {body.get('primary_label') or 'Primary'} vs {body.get('comp_label') or 'Comparison'}"
    else:
        after = engine._safe_float(body.get("target_v_after"))
        if after is None or after <= 0:
            return None
        mode = "ASSUMPTION - user target, not observed after treatment"
    result = engine.estimate_nilsson_range(diag[metric], after)
    result.update(available=True, speed_basis_used="V85 proxy" if use_v85 else "Mean speed (V_mean)", mode_label=mode)
    return result


@app.post("/api/impact")
async def impact(request: Request) -> JSONResponse:
    body = await request.json()
    p_df, _, _, _ = _rows_to_validated_df(body.get("primary_rows"))
    c_df, _, _, _ = _rows_to_validated_df(body.get("comp_rows"))
    p_label = str(body.get("primary_label") or "Primary")
    c_label = str(body.get("comp_label") or "Comparison")
    p_diag = engine.compute_speed_diagnostics(p_df)
    comparison = (
        engine.compare_two_observed(p_df, c_df, label_a=p_label, label_b=c_label)
        if (not p_df.empty and not c_df.empty)
        else None
    )

    try:
        nilsson = _impact_estimate(body, p_diag, c_df)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    curve = [{"v": v, "p_pct": round(engine.who_rosen_sander_fatality_prob(float(v)) * 100.0, 2)} for v in range(10, 111, 2)]
    # Travel speeds are not measured collision speeds.
    obs_markers = []
    refs = [
        {"v": 30, "p_pct": round(engine.who_rosen_sander_fatality_prob(30.0) * 100.0, 1)},
        {"v": 50, "p_pct": round(engine.who_rosen_sander_fatality_prob(50.0) * 100.0, 1)},
    ]

    return JSONResponse(
        _clean(
            {
                "comparison": comparison,
                "nilsson": nilsson,
                "who_curve": curve,
                "who_refs": refs,
                "observed_markers": obs_markers,
            }
        )
    )


# Pinned SHA-256 digests of the two bundled demo illustration photos.
# Hardcoded because Vercel serves public/ from CDN and does NOT bundle public/ inside the Python Lambda.
_DEMO_PHOTO_SHA256 = frozenset({
    "d65597dec328e43ec352327231e35f4e87c140a12f71ea7d056997f71daa5f1b",  # demo-approach.jpg
    "5617cf024166c685f762810726325549b70360f9b0e066eb3564c8f402d0bcfa",  # demo-core.jpg
})


def _dms_to_deg(dms: Any, ref: Any) -> float | None:
    try:
        vals = [float(x) for x in dms]
        if len(vals) != 3 or not all(math.isfinite(v) for v in vals):
            return None
        deg = vals[0] + vals[1] / 60.0 + vals[2] / 3600.0
        r = str(ref or "").strip().upper()
        if r in ("S", "W"):
            deg = -abs(deg)
        elif r in ("N", "E"):
            deg = abs(deg)
        else:
            return None
        return deg
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _extract_exif_gps(photo: Image.Image) -> dict[str, Any] | None:
    try:
        exif = photo.getexif()
        if not exif:
            return None
        gps_ifd = exif.get_ifd(0x8825)
        if not gps_ifd:
            return None
        lat = _dms_to_deg(gps_ifd.get(2), gps_ifd.get(1))
        lon = _dms_to_deg(gps_ifd.get(4), gps_ifd.get(3))
        if lat is None or lon is None:
            return None
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            return None
        if abs(lat) < 1e-6 and abs(lon) < 1e-6:
            return None
        dt_raw = ""
        try:
            exif_ifd = exif.get_ifd(0x8769)
            dt_raw = str(exif_ifd.get(0x9003) or exif.get(0x0132) or "").strip()
        except Exception:
            dt_raw = str(exif.get(0x0132) or "").strip()
        exif_date = ""
        m = re.match(r"(\d{4}):(\d{2}):(\d{2})", dt_raw)
        if m:
            exif_date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        return {"lat": lat, "lon": lon, "date": exif_date}
    except Exception:
        return None


def _parse_site_pin(gps_text: str) -> tuple[float, float] | None:
    m = re.search(r"(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)", str(gps_text or ""))
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return lat, lon


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _photo_geofence_m(corridor_ctx: dict[str, Any] | None) -> float:
    if not corridor_ctx:
        return 1000.0
    marks = corridor_ctx.get("boundaries_m") or []
    try:
        vals = [float(x) for x in marks]
        span = abs(vals[-1] - vals[0]) if len(vals) >= 2 else 150.0
    except (TypeError, ValueError):
        span = 150.0
    return max(500.0, min(2000.0, span + 350.0))


def _fmt_dist(m: float) -> str:
    return f"{m / 1000.0:.2f} km" if m >= 1000.0 else f"{m:.0f} m"


def _report_photos(items: Any, corridor_ctx: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_PHOTOS:
        raise ValueError("Attach one to six site photos before exporting.")
    site_pin = _parse_site_pin((corridor_ctx or {}).get("gps_position", ""))
    max_dist_m = _photo_geofence_m(corridor_ctx)
    decoded = []
    for idx, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError("Each site photo must include JPEG or PNG data.")
        label = str(item.get("label") or f"Site photo {idx}")[:90]
        try:
            raw = base64.b64decode(str(item.get("data_b64") or ""), validate=True)
            if not 0 < len(raw) <= MAX_PHOTO_BYTES:
                raise ValueError
            is_bundled_demo = hashlib.sha256(raw).hexdigest() in _DEMO_PHOTO_SHA256
            with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as photo:
                if photo.width * photo.height > 25_000_000:
                    raise ValueError
                photo.load()
                exif_gps = None if is_bundled_demo else _extract_exif_gps(photo)
                frame = ImageOps.exif_transpose(photo)
                frame.thumbnail((1800, 1800))
                out = io.BytesIO()
                frame.convert("RGB").save(out, format="JPEG", quality=91)
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError("Use a readable JPG or PNG site photo up to 1.5 MB.") from exc

        if is_bundled_demo:
            if "DEMO SAMPLE" not in label.upper():
                label = f"DEMO SAMPLE — {label}"[:90]
            gps_line = "Demo illustration - no field GPS"
            date_line = str(item.get("date") or "")[:30]
            notes_line = str(item.get("notes") or "Demo photo provided for testing PDF report export only. Not real field evidence.")[:220]
        else:
            if exif_gps is None:
                raise ValueError(
                    f"Photo '{label}' has no GPS location metadata (EXIF). Enable camera location tagging and retake on site."
                )
            if site_pin is None:
                raise ValueError(
                    "Set the survey site GPS pin in Survey setup before exporting real site photos so their locations can be verified."
                )
            dist_m = _haversine_m(site_pin[0], site_pin[1], exif_gps["lat"], exif_gps["lon"])
            if dist_m > max_dist_m:
                raise ValueError(
                    f"Location mismatch on '{label}': photo GPS is {_fmt_dist(dist_m)} from the survey pin "
                    f"(max allowed {_fmt_dist(max_dist_m)}). Remove or replace with a photo taken at this site."
                )
            gps_line = f"EXIF GPS VERIFIED: {exif_gps['lat']:.6f}, {exif_gps['lon']:.6f} ({_fmt_dist(dist_m)} from pin)"
            date_line = str(item.get("date") or exif_gps.get("date") or "")[:30]
            notes_line = str(item.get("notes") or "")[:220]

        decoded.append({
            "bytes": out.getvalue(),
            "label": label,
            "date": date_line,
            "gps": gps_line[:100],
            "notes": notes_line,
        })
    return decoded


@app.post("/api/report-preview")
async def report_preview(request: Request) -> Response:
    return await _render_report(request, draft=True)


@app.post("/api/report-pdf")
async def report_pdf(request: Request) -> Response:
    return await _render_report(request, draft=False)


async def _render_report(request: Request, *, draft: bool) -> Response:
    body = await request.json()
    try:
        p_df, _, _, _ = _rows_to_validated_df(body.get("primary_rows"))
        c_df, _, _, _ = _rows_to_validated_df(body.get("comp_rows"))
        base_diag = engine.compute_speed_diagnostics(p_df)
        raw_ctx = body.get("context") or {}
        v85, mode, zone_used = _resolve_approach_v85(base_diag, raw_ctx)
        corridor_ctx = _build_corridor_ctx(raw_ctx, v85, mode)
        corridor_ctx["rate_basis"] = str(body.get("rate_basis") or "CPWD Delhi base schedule")
        corridor_ctx["speed_zone"] = zone_used
        screened_df = engine.screen_treatments(engine.load_treatments(), corridor_ctx)
        vetoed = screened_df.loc[screened_df["status"] == "RED CARD", "treatment_id"].tolist()

        cost_index = _safe_float_or(body.get("cost_index"), 1.0)
        budget_cap = _budget(body)
        dsr_boq_df, dsr_boq_summary = engine.compute_dsr_boq(
            _dsr_df_from_payload(body.get("dsr_rows")),
            cost_index=cost_index,
            budget_cap_inr=budget_cap,
            vetoed_ids=vetoed,
        )
        abstract_cost = engine.compute_abstract_of_cost(
            dsr_boq_summary["capital_total_inr"],
            contingency_pct=_safe_float_or(body.get("contingency_pct"), 0.0),
            centages_pct=_safe_float_or(body.get("centages_pct"), 0.0),
            gst_pct=_safe_float_or(body.get("gst_pct"), 0.0),
        )
        validated_sor, sor_summary = engine.validate_sor_rates(_sor_df_from_payload(body.get("sor_rows")))
        optimizer_result = engine.optimize_packages(
            screened_df, validated_sor, budget_cap_inr=budget_cap, has_observed_speeds=base_diag["has_data"]
        )

        nilsson_info = _impact_estimate(body, base_diag, c_df)

        decoded_photos = [] if draft and not body.get("photos") else _report_photos(body.get("photos"), corridor_ctx)
        if nilsson_info and not nilsson_info["mode_label"].startswith("OBSERVED "):
            nilsson_info = None

        pdf_bytes = report.build_pdf_brief(
            corridor_meta=corridor_ctx,
            diagnostics=base_diag,
            screened_df=screened_df,
            sor_summary=sor_summary,
            optimizer_result=optimizer_result,
            nilsson_info=nilsson_info,
            morth_df=engine.load_morth_baseline(),
            morth_2023_2024_df=engine.load_morth_2023_2024(),
            dsr_boq_df=dsr_boq_df,
            dsr_boq_summary=dsr_boq_summary,
            abstract_cost=abstract_cost,
            signoff=body.get("signoff") or {},
            photos=decoded_photos,
            observations=p_df,
            draft=draft,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    mode = "inline" if draft else "attachment"
    kind = "DRAFT" if draft else "Brief"
    fname = f"SPEEDWISE_{kind}_{_slug(corridor_ctx['location_name'] if corridor_ctx['location_name'] != 'Unspecified' else corridor_ctx['road_class'])}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{mode}; filename="{fname}"', "Cache-Control": "no-store"},
    )


@app.post("/api/export-xlsx")
async def export_xlsx(request: Request) -> Response:
    body = await request.json()
    kind = str(body.get("kind") or "").strip().lower()
    stem = _slug(str(body.get("filename_stem") or "speedwise"))
    sheets: list[dict[str, Any]]

    def _cell(val: Any) -> Any:
        if val is None or isinstance(val, bool):
            return val
        try:
            if pd.isna(val):
                return ""
        except (TypeError, ValueError):
            pass
        return _clean(val)

    def _df_rows(df: pd.DataFrame, cols: list[str]) -> list[list[Any]]:
        return [[_cell(rec.get(c, "")) for c in cols] for rec in df.to_dict(orient="records")]

    if kind == "template":
        cols = list(engine.OBSERVED_EXPORT_COLS)
        guide_rows = [
            ["road_class", " | ".join(engine.ROAD_CLASSES)],
            ["zone", " | ".join(engine.ZONES)],
            ["direction", " | ".join(engine.DIRECTIONS)],
            ["vehicle_class", " | ".join(engine.VEHICLE_CLASSES)],
            ["light_weather", " | ".join(engine.LIGHT_WEATHER_OPTIONS)],
            ["vantage", " | ".join(engine.VANTAGES)],
            ["trap_length_m", "Trap length in metres (positive number)"],
            ["delta_t_s", "Crossing time in seconds (positive number)"],
            ["provenance", "Use OBSERVED for real field timings only"],
        ]
        sheets = [
            {"name": "Observations", "headers": cols, "rows": [], "formats": ["text"] * len(cols)},
            {"name": "Field Guide", "headers": ["Column", "Valid Values / Guidance"], "rows": guide_rows, "formats": ["text", "text"]},
        ]
        fname = "template_speed_trap.xlsx"

    elif kind == "observations":
        raw_rows = body.get("rows") or []
        df = pd.DataFrame(raw_rows) if raw_rows else pd.DataFrame(columns=engine.OBSERVED_EXPORT_COLS)
        cols = list(engine.OBSERVED_EXPORT_COLS)
        for c in cols:
            if c not in df.columns:
                df[c] = ""
        num_map = {"trap_length_m": "dec2", "delta_t_s": "dec2", "speed_kmh": "dec2"}
        sheets = [
            {
                "name": "Observations",
                "headers": cols,
                "rows": _df_rows(df, cols),
                "formats": [num_map.get(c, "text") for c in cols],
            }
        ]
        if not df.empty:
            cleaned, _, _, _ = engine.validate_observed_df(df)
            if not cleaned.empty:
                diag = engine.compute_speed_diagnostics(cleaned)
                zs = diag.get("zone_summary")
                if isinstance(zs, pd.DataFrame) and not zs.empty:
                    zcols = list(zs.columns)
                    zfmts = [
                        "int" if c in ("n", "flagged_n") else ("dec2" if any(k in c for k in ("kmh", "v50", "v85", "vmean", "mean", "std", "min", "max", "delta", "speed")) else "text")
                        for c in zcols
                    ]
                    sheets.append({"name": "Zone Summary", "headers": zcols, "rows": _df_rows(zs, zcols), "formats": zfmts})
        sheets.append({
            "name": "Notes",
            "headers": ["Item", "Detail"],
            "rows": [
                ["Exported by", "SPEEDWISE (zero synthetic data)"],
                ["Stretch", str(body.get("stretch_name") or "Unspecified")],
                ["Row count", len(df)],
                ["Units", "Trap length in metres (m); time in seconds (s); speed in km/h"],
            ],
            "formats": ["text", "text"],
        })
        fname = f"{stem}.xlsx"

    elif kind == "boq":
        rows = body.get("rows") or []
        cols = [
            "item_code", "schedule_doc", "mapped_treatments", "description", "unit",
            "rate_inr", "adjusted_rate_inr", "qty", "capital_total_inr",
            "annual_om_inr", "replacement_years", "replacement_inr",
            "lifecycle_5yr_inr", "lifecycle_status", "source_url",
        ]
        df = pd.DataFrame(rows) if rows else pd.DataFrame(columns=cols)
        for c in cols:
            if c not in df.columns:
                df[c] = ""
        fmt_map = {
            "rate_inr": "inr", "adjusted_rate_inr": "inr", "qty": "dec2",
            "capital_total_inr": "inr", "annual_om_inr": "inr",
            "replacement_years": "dec1", "replacement_inr": "inr", "lifecycle_5yr_inr": "inr",
        }
        sheets = [{
            "name": "BoQ & Rates",
            "headers": cols,
            "rows": _df_rows(df, cols),
            "formats": [fmt_map.get(c, "text") for c in cols],
        }]
        cost_index = _safe_float_or(body.get("cost_index"), 1.0)
        cap_sum = float(pd.to_numeric(df["capital_total_inr"], errors="coerce").fillna(0.0).sum()) if not df.empty else 0.0
        abstract = engine.compute_abstract_of_cost(
            cap_sum,
            contingency_pct=_safe_float_or(body.get("contingency_pct"), 0.0),
            centages_pct=_safe_float_or(body.get("centages_pct"), 0.0),
            gst_pct=_safe_float_or(body.get("gst_pct"), 0.0),
        )
        sheets.append({
            "name": "Abstract of Cost",
            "headers": ["Line Item", "Rate / %", "Amount (₹)"],
            "rows": [
                ["Rate Basis", str(body.get("rate_basis") or "CPWD Delhi base schedule"), ""],
                ["Cost Multiplier", cost_index, ""],
                ["Direct Capital Subtotal", "", abstract.get("capital_subtotal_inr", cap_sum)],
                ["Contingencies", f"{_safe_float_or(body.get('contingency_pct'), 0.0):.2f}%", abstract.get("contingency_inr", 0.0)],
                ["Work-charged / Centages", f"{_safe_float_or(body.get('centages_pct'), 0.0):.2f}%", abstract.get("centages_inr", 0.0)],
                ["GST", f"{_safe_float_or(body.get('gst_pct'), 0.0):.2f}%", abstract.get("gst_inr", 0.0)],
                ["Grand Total (Estimated)", "", abstract.get("grand_total_inr", cap_sum)],
            ],
            "formats": ["text", "text", "inr"],
            "bold_rows": {6},
        })
        sheets.append({
            "name": "Notes",
            "headers": ["Topic", "Note"],
            "rows": [
                ["Base Prices", "18 CPWD DSR items (Civil 2023 Ch.16 & Electrical 2025 Ch.8/12) + 2 quote-only placeholders"],
                ["O&M & Replacement", "Blank maintenance/replacement fields remain TBD and are not fabricated"],
                ["Overheads", "Default 0%; verify contingencies, centages, and GST against applicable State PWD rules"],
                ["Lifecycle Formula", "Capital + (5 × Annual O&M) + Replacement (once if 0 < cycle ≤ 5 yr)"],
            ],
            "formats": ["text", "text"],
        })
        fname = "speedwise_cpwd_dsr_boq.xlsx"

    elif kind == "sor_template":
        rows = body.get("rows") or []
        cols = [
            "treatment_id", "treatment_name", "unit_basis", "capital_inr",
            "annual_om_inr", "replacement_years", "replacement_inr",
            "source_doc", "source_page_or_item", "effective_date", "verified_flag",
        ]
        df = pd.DataFrame(rows) if rows else engine.load_sor_rates()
        for c in cols:
            if c not in df.columns:
                df[c] = ""
        fmt_map = {"capital_inr": "inr", "annual_om_inr": "inr", "replacement_years": "dec1", "replacement_inr": "inr"}
        sheets = [
            {"name": "State SoR Rates", "headers": cols, "rows": _df_rows(df, cols), "formats": [fmt_map.get(c, "text") for c in cols]},
            {
                "name": "Instructions",
                "headers": ["Field", "Requirement"],
                "rows": [
                    ["source_doc", "Exact title of official State PWD / R&B / PMGSY SoR PDF"],
                    ["source_page_or_item", "Item code and PDF page number"],
                    ["effective_date", "Effective date of the schedule"],
                    ["verified_flag", "Set TRUE only after verifying rates against the official PDF"],
                ],
                "formats": ["text", "text"],
            },
        ]
        fname = "state_sor_rates.xlsx"
    else:
        raise HTTPException(status_code=400, detail=f"Unknown Excel export kind: {kind}")

    data = xlsx_export.build_xlsx(sheets)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"},
    )


@app.post("/api/visit")
def log_anonymous_visit(request: Request) -> dict[str, str]:
    """Optional anonymous visit alert (coarse region only; zero names, IPs, or form inputs).

    Disabled unless TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set as server environment variables.
    """
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return {"status": "disabled"}
    city = urllib.parse.unquote(request.headers.get("x-vercel-ip-city", "")).strip()[:80]
    region = urllib.parse.unquote(request.headers.get("x-vercel-ip-country-region", "")).strip()[:40]
    country = request.headers.get("x-vercel-ip-country", "").strip()[:10]
    loc = ", ".join(p for p in (city, region, country) if p) or "Unknown region"
    ist = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y, %H:%M IST")
    msg = f"Speedwise visit\nRegion: {loc}\nTime: {ist}"
    try:
        payload = json.dumps({"chat_id": chat_id, "text": msg}).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=4):
            pass
    except Exception:
        return {"status": "skipped"}
    return {"status": "sent"}


# Local uvicorn fallback — on Vercel, public/ is served directly from the CDN.
_STATIC_ALLOWLIST = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/demo-approach.jpg": ("demo-approach.jpg", "image/jpeg"),
    "/demo-core.jpg": ("demo-core.jpg", "image/jpeg"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/public-sans.woff2": ("public-sans.woff2", "font/woff2"),
    "/public-sans-LICENSE.txt": ("public-sans-LICENSE.txt", "text/plain"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
    "/expressway.jpg": ("expressway.jpg", "image/jpeg"),
    "/cities.json": ("cities.json", "application/json"),
    "/roads.js": ("roads.js", "application/javascript; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


@app.get("/{full_path:path}", include_in_schema=False)
def static_fallback(full_path: str) -> FileResponse:
    key = "/" + full_path.lstrip("/")
    if key in _STATIC_ALLOWLIST:
        fname, media_type = _STATIC_ALLOWLIST[key]
        path = PUBLIC_DIR / fname
        if path.exists():
            return FileResponse(path, media_type=media_type)
    raise HTTPException(status_code=404, detail="Not found")
