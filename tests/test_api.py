"""Smoke tests for the stateless FastAPI wrapper (api/index.py) without extra deps."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.index import app  # noqa: E402


def _asgi_request(method: str, path: str, body: dict | None = None) -> tuple[int, dict[str, str], bytes]:
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    headers = [(b"content-type", b"application/json")] if body is not None else []
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }
    sent = False
    status = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        # Block like a real HTTP server until the request finishes; immediate disconnect aborts FileResponse.
        await asyncio.Event().wait()
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            for k, v in message.get("headers", []):
                resp_headers[k.decode("latin-1").lower()] = v.decode("latin-1")
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    asyncio.run(app(scope, receive, send))
    return status, resp_headers, b"".join(chunks)


def test_api_bootstrap_health_and_static():
    st, _, body = _asgi_request("GET", "/api/health")
    assert st == 200
    assert json.loads(body)["synthetic_rows"] == 0

    st, _, body = _asgi_request("GET", "/api/bootstrap")
    assert st == 200
    data = json.loads(body)
    assert len(data["treatments"]) == 9
    assert len(data["cpwd_dsr"]) == 20  # 18 real DSR + 2 blank NON_DSR_MARKET_RATE rows
    assert len(data["morth_2023_2024"]) == 13
    assert data["discovered_csvs"] == []

    st, hdrs, html_bytes = _asgi_request("GET", "/")
    assert st == 200
    assert b"SPEEDWISE" in html_bytes
    assert "text/html" in hdrs["content-type"]


def _photo_fixture(lat: float | None = 22.5645, lon: float | None = 72.9289, label: str = "Test fixture"):
    import base64
    import io
    from PIL import Image

    img = Image.new("RGB", (16, 12), "gray")
    blob = io.BytesIO()
    if lat is not None and lon is not None:
        def _dms(val: float):
            a = abs(val)
            d = int(a)
            m = int((a - d) * 60)
            s = round((a - d - m / 60) * 3600, 3)
            return (float(d), float(m), float(s))

        exif = img.getexif()
        exif[0x8825] = {
            1: "N" if lat >= 0 else "S",
            2: _dms(lat),
            3: "E" if lon >= 0 else "W",
            4: _dms(lon),
        }
        img.save(blob, format="JPEG", exif=exif.tobytes())
    else:
        img.save(blob, format="PNG")
    return {"label": label, "data_b64": base64.b64encode(blob.getvalue()).decode()}


def test_pdf_rejects_missing_corrupt_and_excess_photos():
    for photos in ([], [{"data_b64": "YQ=="}], [{"data_b64": "bad!"}], [_photo_fixture()] * 7):
        status, _, _ = _asgi_request("POST", "/api/report-pdf", {"photos": photos})
        assert status == 400


def test_report_preview_is_distinct_from_export():
    status, headers, draft = _asgi_request("POST", "/api/report-preview", {})
    assert status == 200 and draft.startswith(b"%PDF-")
    assert "DRAFT" in headers["content-disposition"]
    assert headers["content-disposition"].startswith("inline")
    status, _, _ = _asgi_request("POST", "/api/report-pdf", {"draft": True})
    assert status == 400


def test_api_core_workflows_and_empty_pdf():
    st, _, body = _asgi_request("POST", "/api/trap-speed", {"trap_length_m": 30, "delta_t_s": 1.4})
    assert st == 200
    calc = json.loads(body)
    assert calc["trap_too_short"] is True

    st, _, body = _asgi_request("POST", "/api/screen", {"rows": [], "context": {"road_class": "NH", "hgv_pct": 20}})
    assert st == 200
    scr = json.loads(body)
    assert scr["speed_source_mode"] == "NO_SPEED_DATA"
    assert scr["counts"]["red"] >= 2

    st, _, body = _asgi_request(
        "POST",
        "/api/dsr-estimate",
        {"rows": [], "context": {"road_class": "NH"}, "cost_index": 1.0, "budget_cap_inr": 500000},
    )
    assert st == 200
    est = json.loads(body)
    assert est["boq_summary"]["active_items"] == 0
    assert est["sor_summary"]["verified_rows"] == 0

    st, _, body = _asgi_request("POST", "/api/impact", {"primary_rows": []})
    assert st == 200
    imp = json.loads(body)
    assert imp["nilsson"] is None
    assert len(imp["who_curve"]) > 20

    st, hdrs, pdf_bytes = _asgi_request(
        "POST",
        "/api/report-pdf",
        {"photos": [_photo_fixture()], "context": {"road_class": "NH", "gps_position": "22.564500, 72.928900 ±15 m"}, "primary_rows": [], "cost_index": 1.0, "budget_cap_inr": 500000},
    )
    assert st == 200
    assert hdrs["content-type"] == "application/pdf"
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 5000


def test_api_speed_basis_distinction_and_frontend_assets():
    # Inline test-only rows where median (V50) and arithmetic mean (V_mean) intentionally differ.
    sample_rows = [
        {"stretch_name": "T", "road_class": "NH", "zone": "Upstream", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 4.5, "light_weather": "Day/Clear", "vantage": "Overbridge/Elevated"},  # 40.0
        {"stretch_name": "T", "road_class": "NH", "zone": "Upstream", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 4.0, "light_weather": "Day/Clear", "vantage": "Overbridge/Elevated"},  # 45.0
        {"stretch_name": "T", "road_class": "NH", "zone": "Upstream", "direction": "Approach", "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 2.0, "light_weather": "Day/Clear", "vantage": "Overbridge/Elevated"},  # 90.0
    ]

    st, _, body = _asgi_request("POST", "/api/diagnostics", {"rows": sample_rows, "class_filter": ["Car/SUV"]})
    assert st == 200
    diag = json.loads(body)["diagnostics"]
    assert diag["overall_v50"] == 45.0
    assert round(diag["overall_vmean"], 2) == round((40.0 + 45.0 + 90.0) / 3.0, 2)
    assert diag["overall_vmean"] != diag["overall_v50"]

    # Explicit "Mean speed (V_mean)" uses V_mean, legacy "V50 / Mean speed" stays compatible, "V85 proxy" uses V85.
    st_m, _, body_m = _asgi_request("POST", "/api/impact", {"primary_rows": sample_rows, "speed_basis": "Mean speed (V_mean)", "target_v_after": 40.0})
    st_l, _, body_l = _asgi_request("POST", "/api/impact", {"primary_rows": sample_rows, "speed_basis": "V50 / Mean speed", "target_v_after": 40.0})
    st_85, _, body_85 = _asgi_request("POST", "/api/impact", {"primary_rows": sample_rows, "speed_basis": "V85 proxy", "target_v_after": 40.0})
    assert st_m == st_l == st_85 == 200
    nil_m = json.loads(body_m)["nilsson"]
    nil_l = json.loads(body_l)["nilsson"]
    nil_85 = json.loads(body_85)["nilsson"]
    assert nil_m["v_before_kmh"] == diag["overall_vmean"]
    assert nil_l["v_before_kmh"] == diag["overall_vmean"]
    assert nil_85["v_before_kmh"] == diag["overall_v85"]
    assert nil_m["speed_basis_used"] == "Mean speed (V_mean)"
    assert nil_85["speed_basis_used"] == "V85 proxy"

    # Redesigned frontend static assets served cleanly with zero missing endpoints
    for route, mime, token in (
        ("/", "text/html", b'form id="engineerForm"'),
        ("/", "text/html", b'form id="surveyForm"'),
        ("/", "text/html", b'id="btnNextZone"'),
        ("/roads.js", "application/javascript", b"treatmentDiagramSvg"),
        ("/expressway.jpg", "image/jpeg", b"\xff\xd8"),
        ("/cities.json", "application/json", b"Ahmedabad"),
        ("/mark.svg", "image/svg+xml", b"<svg"),
        ("/public-sans.woff2", "font/woff2", b"wOF2"),
        ("/style.css", "text/css", b".dial-face"),
        ("/app.js", "application/javascript", b"renderCorridorSchematicSvg"),
    ):
        st, hdrs, data = _asgi_request("GET", route)
        assert st == 200
        assert mime in hdrs["content-type"]
        assert token in data

def test_assessment_requires_evidence_and_preserves_linked_runs():
    # Test fixtures only. No observations are installed in the field instrument.
    base = dict(stretch_name="Test", road_class="NH", direction="Departure", vehicle_class="2W",
                trap_length_m=42, delta_t_s=3, light_weather="Day/Clear", vantage="Footpath/Setback",
                run_id="test-run")
    rows = [dict(base, zone=z) for z in ("Exit","Settlement Core","Gateway","Upstream")]
    status, _, result = _asgi_request("POST", "/api/diagnostics", {"rows": rows})
    assert status == 200
    diag = json.loads(result)["diagnostics"]
    assert diag["overall_n"] == 4
    assert all(r["run_id"] == "test-run" and r["speed_kmh"] == 50.4 for r in diag["filtered_df"])
    _, _, s = _asgi_request("POST", "/api/screen", {"rows": rows})
    assert json.loads(s)["approach_v85"] is None
    assert json.loads(s)["counts"]["eligible"] == 0
    _, _, s = _asgi_request("POST", "/api/screen", {"rows": rows + [
        dict(base, zone="Gateway", direction="Approach", delta_t_s=4, run_id="another-run")
    ]})
    result = json.loads(s)
    assert result["approach_v85"] == 37.8
    assert result["zone_used"] == "Gateway" and result["sample_n"] == 1
    _, _, impact = _asgi_request("POST", "/api/impact", {"primary_rows": rows})
    assert json.loads(impact)["nilsson"] is None
    _, _, impact = _asgi_request("POST", "/api/impact", {"primary_rows": rows, "use_comp_after": True, "comp_rows": rows})
    assert json.loads(impact)["nilsson"]["change_pct_elvik_4_1"] == 0
    _, _, estimate = _asgi_request("POST", "/api/dsr-estimate", {"budget_cap_inr": None})
    summary = json.loads(estimate)["boq_summary"]
    assert summary["budget_cap_inr"] is None and summary["within_budget"] is None
    status, _, _ = _asgi_request("POST", "/api/dsr-estimate", {"budget_cap_inr": -1})
    assert status == 400
    status, _, pdf = _asgi_request("POST", "/api/report-pdf", {
        "budget_cap_inr": None, "primary_rows": rows,
        "context": {"boundaries_m": [0,42,84,126,168], "stretch_name": "Test", "gps_position": "22.564500, 72.928900 ±10 m"},
        "photos": [_photo_fixture()],
        "signoff": {"name":"Test", "office":"Office", "designation":"Engineer"},
    })
    assert status == 200 and pdf.startswith(b"%PDF-")


def test_excel_exports_single_help_button_and_demo_photos():
    import io
    import zipfile
    import xlsx_export

    # Single Lifecycle columns info button & Excel export labels (no CSV export buttons left)
    st, _, html_bytes = _asgi_request("GET", "/")
    assert st == 200
    html = html_bytes.decode("utf-8")
    assert html.count("data-boq-help") == 1
    assert "Export BoQ CSV" not in html
    assert "Export stopwatch CSV" not in html
    assert "Export combined active CSV" not in html
    assert "Download 9-row template CSV" not in html
    assert "btnLoadDemoPhotos" in html

    # Demo illustration photos served cleanly
    for route in ("/demo-approach.jpg", "/demo-core.jpg"):
        st, hdrs, raw = _asgi_request("GET", route)
        assert st == 200 and "image/jpeg" in hdrs["content-type"] and raw.startswith(b"\xff\xd8")

    # All 4 Excel workbook exports return valid OOXML .xlsx files
    sample_obs = [{
        "stretch_name": "T", "road_class": "NH", "zone": "Upstream", "direction": "Approach",
        "vehicle_class": "Car/SUV", "trap_length_m": 50, "delta_t_s": 3.0,
        "light_weather": "Day/Clear", "vantage": "Footpath/Setback", "provenance": "OBSERVED",
    }]
    for payload, expected_sheet in (
        ({"kind": "template"}, "Observations"),
        ({"kind": "observations", "rows": sample_obs, "stretch_name": "T"}, "Zone Summary"),
        ({"kind": "boq", "rows": [{"item_code": "16.1", "description": "Test", "unit": "sqm", "rate_inr": 100, "adjusted_rate_inr": 100, "qty": 2, "capital_total_inr": 200}], "cost_index": 1.0}, "Abstract of Cost"),
        ({"kind": "sor_template", "rows": []}, "State SoR Rates"),
    ):
        st, hdrs, data = _asgi_request("POST", "/api/export-xlsx", payload)
        assert st == 200
        assert "spreadsheetml.sheet" in hdrs["content-type"]
        assert data.startswith(b"PK\x03\x04")
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
            assert expected_sheet in wb_xml
        if payload["kind"] == "observations":
            parsed = xlsx_export.read_xlsx_rows(data)
            assert len(parsed) == 1 and parsed[0]["stretch_name"] == "T"
        if payload["kind"] == "boq":
            parsed = xlsx_export.read_xlsx_rows(data)
            assert len(parsed) == 1 and parsed[0]["item_code"] == "16.1"

    # Demo photo allowlist is SHA-256 verified (spoofed label without EXIF GPS must be rejected)
    import base64
    spoof_demo = _photo_fixture(lat=None, lon=None, label="DEMO SAMPLE — Fake")
    st_spoof, _, body_spoof = _asgi_request("POST", "/api/report-pdf", {"photos": [spoof_demo]})
    assert st_spoof == 400 and b"GPS" in body_spoof

    # Missing GPS on real photo rejected; missing site pin rejected; wrong location rejected; matching location accepted
    site_ctx = {"boundaries_m": [0, 30, 70, 120, 150], "gps_position": "22.564500, 72.928900 ±12 m"}
    st_nop, _, _ = _asgi_request("POST", "/api/report-pdf", {"context": {}, "photos": [_photo_fixture(22.5645, 72.9289)]})
    assert st_nop == 400
    st_far, _, body_far = _asgi_request("POST", "/api/report-pdf", {"context": site_ctx, "photos": [_photo_fixture(23.0225, 72.5714, "Wrong city")]})
    assert st_far == 400 and b"Location mismatch" in body_far
    st_ok, _, pdf_ok = _asgi_request("POST", "/api/report-pdf", {"context": site_ctx, "photos": [_photo_fixture(22.5649, 72.9291, "On site")]})
    assert st_ok == 200 and pdf_ok.startswith(b"%PDF-")

    # Exact bundled demo photo still works for reviewer PDF export testing (and pinned hashes match disk)
    import hashlib
    from api.index import _DEMO_PHOTO_SHA256
    for fn in ("demo-approach.jpg", "demo-core.jpg"):
        assert hashlib.sha256((Path("public") / fn).read_bytes()).hexdigest() in _DEMO_PHOTO_SHA256
    real_demo = {"label": "DEMO SAMPLE — Approach transition", "data_b64": base64.b64encode(Path("public/demo-approach.jpg").read_bytes()).decode()}
    st, _, pdf = _asgi_request("POST", "/api/report-pdf", {"photos": [real_demo]})
    assert st == 200 and pdf.startswith(b"%PDF-")

    # Attributed real Kolkata Zenodo 11235335 sample endpoint serves 299 valid rows
    st_k, _, body_k = _asgi_request("GET", "/api/kolkata-sample")
    assert st_k == 200
    k_data = json.loads(body_k)
    assert len(k_data["rows"]) == 299
    assert k_data["errors"] == []

    # Anonymous visit endpoint is a safe no-op without server env vars
    st_v, _, body_v = _asgi_request("POST", "/api/visit")
    assert st_v == 200
    assert json.loads(body_v)["status"] == "disabled"

