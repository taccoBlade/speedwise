# SPEEDWISE — Rural Road Safety Field Instrument, IRC:99-2018 Screener & State SoR Cost Estimator

**IIT Madras CoERS Road Safety Hackathon 2027 — Theme 01: Safer Speeds on Rural Roads & Highways**

> **Zero Synthetic Data Statement:** This repository ships with **0 synthetic, simulated, or placeholder speed, crash, or ₹ unit-rate records**. Every output carries an explicit provenance tag: `OBSERVED` (real user-recorded roadside/video-timestamp trap logs), `SOURCED` (verified published standards, official MoRTH/SoR documents, and peer-reviewed constants), `DERIVED` (deterministic math computed live from `OBSERVED` + `SOURCED` inputs), or `ASSUMPTION` (user-entered estimates such as pre-survey V85, Cost Index ≠ 1.00, overheads, or target `V_after` — never mixed with `OBSERVED` readings).

---

## Interface Snapshots (Current UI — 0 Observed Readings)

All captures below come directly from the live web app (`api/index.py` + `public/`) with **0 pre-loaded speed observations**.

| Step 1 — Engineer Details | Step 2 — Survey Setup (GPS, Modes & Units) |
| --- | --- |
| ![Engineer details](docs/screenshots/engineer.png) | ![Survey setup](docs/screenshots/survey-setup.png) |

| Step 3 — Field Stopwatch (Desktop) | Mobile (390×844) — Frosted Bottom Dock |
| --- | --- |
| ![Field stopwatch desktop](docs/screenshots/stopwatch.png) | ![Field stopwatch mobile](docs/screenshots/mobile-stopwatch.png) |

| Road Treatments (Axonometric Concept SVGs) | Engineering Report (Photos First, Export Last) |
| --- | --- |
| ![Road treatments](docs/screenshots/treatments.png) | ![Engineering report](docs/screenshots/report.png) |

---

## Web Workflow

1. **Engineer details:** Enter full name, designation, and office location (with offline autocomplete from a bundled GeoNames Indian cities extract), or click **`Preview as Reviewer →`** to skip typing during evaluation. This records report authorship only — it does not authenticate an account.
2. **Survey setup:**
   - **Optional real Kolkata dataset loader:** A **`REAL PUBLISHED DATA`** card at the top of Step 2 loads **299 real 1Hz smartphone GNSS car probe timings (92 linked passes)** from Webel More, Salt Lake Sector V, Kolkata (Zenodo [`10.5281/zenodo.11235335`](https://doi.org/10.5281/zenodo.11235335), CC BY 4.0) and auto-fills location, stretch ID, road class (`NH` / `Footpath/Setback` enum mapping disclosed explicitly), GPS pin, and all 5 chainage marks (`0, 50, 100, 150, 200 m`) in one click.
   - **Auto-detect location, road & class:** Clicking **Detect my location** acquires GPS coordinates, automatically fills **Survey location** (via OpenStreetMap Nominatim, falling back to Photon, then the bundled offline GeoNames city list within 50 km), and suggests **Road / stretch ID** and **Road class** (`NH`, `SH`, `ODR`, `PMGSY`) when mapped. If you already typed a custom place, it offers a one-click `Use detected: …` button instead of overwriting silently. **Find nearby roads** merges Nominatim and Photon lookups; **Verify pin on map ↗** opens OpenStreetMap in a new tab if you want to double-check the pin.
   - **Inline road & class guidance:** **Road / stretch ID** shows an inline hint (highway number, road name, or custom field ID such as `SITE-01`). **Road class** displays full labels (`NH — National Highway`, `SH — State Highway`, `ODR — Other District / MDR`, `PMGSY — Rural / Village Road`) and explains treatment constraints underneath.
   - **Three chainage measurement modes:**
     - **Five boundaries** — five cumulative readings in strictly increasing or decreasing order. If non-monotonic readings look like tape resets (e.g. `10, 25, 65, 45, 25` or `0+010, 0+025, 0+065, 0+045, 0+025`), an inline **`Switch to Start + zone lengths`** button converts and carries them over in one click.
     - **Start + zone lengths** — starting chainage plus four independent positive lengths measured end-to-end by resetting the tape at each zone boundary (supports increasing or decreasing chainage).
     - **Zone lengths only** — four independent positive zone lengths starting at `0 m`, for rural roads with no milestone posts.
   - **Standard Indian & SI survey units:** Enter distances in **IRC / Metric** (`m`, `km`, `km + m` chainage, `hm`, `cm`), **Imperial / Indian field** (`ft`, `yd / gaz` at `0.9144 m`), or **Survey chains** (`20 m` metric chain, `30 m` metric chain, `66 ft` Gunter’s chain, `100 ft` engineering chain). All values are converted to exact millimetres/metres internally for speed physics, BoQ, and PDF export, with both converted metres and original units shown in the preview.
   - **Site conditions (optional):** Record up to 9 site checks for treatment screening; unknown fields stay blank and screening remains provisional until complete.
3. **Field stopwatch:**
   - Starts with a clean header (**Edit survey** link only, no repeated site subtext). When Kolkata or another spreadsheet is loaded, a sleek 1-line strip right above the controls points straight to **`View Corridor analysis →`**.
   - **Explicit choices before timing:** All four settings above the vehicle class icons (**Survey zone**, **Direction**, **Weather & light**, **Observer position**) start blank and highlighted in amber until explicitly selected. Attempting to start early focuses the first missing selector and shows a prompt that auto-dismisses once all four are chosen.
   - Uses a monotonic clock (`performance.now()`) with a circular 60-second dial, `All zones` 4-zone pass (sharing one boundary and one `run_id`), single-zone mode, or recorded video timestamps (`Use recorded video`). Supports `Space` on desktop, **Cancel run**, **Undo last**, and per-row deletion in **Recent observations**.
   - Local setup and completed readings persist in `localStorage` at this browser address. Imported CSVs, cost edits, site photos, and verification checkboxes are session-only — export a CSV backup before clearing storage or switching browsers.
4. **Fluid navigation & selection controls:** Both the desktop top bar and the mobile frosted-glass bottom dock feature zero-dependency, GPU-composited spring animations (`layoutId`-style gliding active pill, lifted active icon, tactile press feedback, fade+slide view transitions, and gliding pills across segmented mode/filter selectors), while respecting `prefers-reduced-motion: reduce`.

---

## 1. Theme and Problem

- **Theme:** Theme 01 — *Safer Speeds on Rural Roads & Highways*
- **Protected Road Users:** Pedestrians, schoolchildren, 2-wheeler riders, cyclists, and agricultural / slow-moving traffic.
- **Target Settings:** Rural market settlements, village school stretches, and NH/SH speed-transition zones.
- **Problem Statement:** Highway speeds entering unlit rural settlements in India drop abruptly without radar-gun monitoring or auditable speed-transition screening at the PWD/PMGSY division level. As a result, high-speed corridors frequently receive hazardous circular speed humps, unlit horizontal deflections, or markings that fail in monsoon rain and allow off-road shoulder bypasses—endangering the exact vulnerable road users they are meant to protect.

## 2. Solution Overview

**SPEEDWISE** is a stopwatch with a deterministic transportation engineering engine behind it, built for **State PWD / R&B divisions, PMGSY PIU engineers, and road safety auditors**. It ships as:

1. **Web Field Instrument (`api/index.py` + `public/`):** Zero-build, mobile-first web UI (bundled font & city list, inline SVG schematics, `localStorage` persistence for local observations and setup, zero external JS/CSS CDNs) deployed on Vercel.
2. **Local Technical Fallback (`app.py`):** Offline 5-tab Streamlit application sharing the exact same deterministic core (`engine.py` and `report.py`).

It turns safe roadside or fixed-frame video timestamp observations into auditable speed-transition diagnostics, `IRC:99-2018` eligibility/veto cards, CPWD DSR / swappable State SoR cost estimates, literature-bounded safety estimates, and a one-click A4 PDF engineering brief.

## 3. How It Works (Architecture & 5 Main Views + Sources)

```text
data/observed/*.csv (real field logs)   ──┐
data/sourced/irc99_treatments.csv       ──┼──► engine.py (pure deterministic math)
data/sourced/cpwd_dsr_road_safety_rates ──┤       ├──► api/index.py + public/ (Web Field Instrument)
data/sourced/morth_baseline_2023_2024   ──┤       ├──► app.py (Local Streamlit fallback)
data/sourced/official_references_verif. ──┘       └──► report.py (ReportLab A4 PDF)
```

### Web views

1. **Stopwatch** — Monotonic-clock circular dial, explicit blank-until-selected survey settings, 4 vehicle-class cards, 4-zone linked runs (`run_id`) or single-zone / video timestamp entry, undo/delete, CSV import/export.
2. **Corridor** — Compares `V85`, median (`V50`), and mean (`V_mean`) across zones, directions, vehicle classes, and individual linked passes (`Follow a vehicle`). Filters apply only here. Expand technical panels for distributions, uncertainty, transitions, and audit tables.
3. **Treatments** — Nine options (`T1`–`T9`) with original axonometric concept SVG illustrations (`public/roads.js`), tap-to-enlarge modal with a **Highlight feature** toggle, left-hand traffic callouts, and direct `IRC:35-2015`, `IRC:67-2012`, `IRC:99-2018`, and MoRTH PDF `#page=` links. Screening uses observed approach `V85` at Upstream or, when unavailable, Gateway (or an explicit `ASSUMPTION` pre-survey estimate).
4. **Cost** — Groups **Recommended (`ELIGIBLE`)** solutions from your survey right at the top, with **Conditional** options below (collapsed once eligible solutions are identified) and **Vetoed / non-DSR (`T1`/`T2`)** options collapsed at the bottom (auto-expanding if a quantity is entered). Banner & drawer counts match **Treatments** across all 9 treatments (`T1`–`T9`), including live `T1`/`T2` veto reasons. Corridor-length-aware **indicative recommended quantities** appear per CPWD DSR item under a prominent red **`Engineer review mandatory`** warning, keeping `ESTIMATED WORKS COST = ₹0` until explicitly applied via **`Use X`** / **`Apply suggested`** or edited. Uses bundled Delhi base rates checked against official CPWD publications (`DSR Civil 2023 Ch.16` / `DSR Electrical 2025 Ch.8/12`; Gujarat rates are not included). Budget cap is optional. Advanced mode provides the 20-row BoQ editor, overheads (defaulting to `0%`), and a swappable State SoR `.xlsx`/`.csv` template.
5. **Report** — Opens directly with **Site photographs** at the top (`1–6` geotagged JPG photos with **mandatory EXIF GPS metadata** matching the survey pin geofence; photos missing GPS are blocked at upload and wrong-location photos are flagged and block PDF export; verified coordinates print inside the PDF photo register). Two clearly stamped **`DEMO ILLUSTRATION · NOT FIELD EVIDENCE`** sample photos are pre-loaded (validated server-side by SHA-256 allowlist) so reviewers can test PDF export immediately. Below follow the full survey summary, site verification & engineer notes, optional repeat-survey / research-only impact models, field failure-mode checks, and the **Preview & export report** card at the bottom.
6. **Sources** — Accessible via the sleek **`Sources & methods`** link at the bottom-right of the footer (kept out of the main 5-tab bar). Contains the 13-row MoRTH 2023–2024 baseline table, provenance definitions & engineering formulas, complete standards/literature/software citations, Indian standards for the drawings & materials (`IRC:99-2018`, `IRC:67-2012`, `IRC:35-2015`, MoRTH portal, BIS `IS 164:2023` & `IS 15658:2021`), and map/place/photo credits.

### Repository Layout

- `api/index.py` — Stateless FastAPI wrapper for Vercel reusing `engine.py`, `report.py` & `xlsx_export.py` (draft preview vs EXIF-GPS-verified final PDF export, multi-sheet `.xlsx` exports & round-trip `.xlsx`/`.csv` import, SHA-256 demo-photo allowlist, optional env-gated anonymous `/api/visit` coarse-region ping)
- `xlsx_export.py` — Zero-dependency pure-Python OOXML `.xlsx` workbook writer & reader (styled headers, frozen panes, auto-filters, numeric & `₹` formats)
- `public/` — Zero-build web field instrument (no external CDN dependencies):
  - `index.html`, `style.css`, `app.js` — 3-step setup, 6-view UI, auto-GPS/Nominatim/Photon lookup, chainage/unit engine, client-side EXIF GPS parsing & orientation-safe splicing, spring animations
  - `roads.js` — 9 original axonometric SVG concept illustrations (`T1`–`T9`)
  - `cities.json` — Filtered GeoNames `cities1000` Indian cities extract (offline autocomplete & fallback)
  - `demo-approach.jpg`, `demo-core.jpg` — Clearly stamped `DEMO ILLUSTRATION · NOT FIELD EVIDENCE` sample photos for reviewer PDF export testing
  - `expressway.jpg`, `mark.svg` — Opening photo (CC0) and Speedwise brand mark / favicon
  - `public-sans.woff2`, `public-sans-LICENSE.txt` — Locally bundled Public Sans variable font
- `app.py` — Local offline 5-tab Streamlit fallback UI (with `.xlsx` downloads)
- `engine.py` — Pure deterministic domain logic (zero UI imports)
- `report.py` — ReportLab A4 PDF brief exporter (supports draft preview watermarks, verified EXIF GPS register lines, and stamped cover/register demo photos)
- `run_local.py`, `Start Speedwise.cmd` — One-click Windows local launcher (`http://127.0.0.1:8001/`)
- `data/observed/` — Empty field CSV drop-in folder (`README_SCHEMA.md` + header-only `template_speed_trap.csv` with `run_id`)
- `data/sourced/` — `irc99_treatments.csv`, `cpwd_dsr_road_safety_rates.csv` (18 real CPWD DSR items + 2 blank non-DSR rows), `morth_baseline_2023_2024.csv` (13 rows), `official_references_verified.csv`, `sor_rates_template.csv` (blank ₹ template), `morth_baseline_schema.csv` (schema-only), `literature_constants.csv`
- `tests/test_engine.py`, `tests/test_api.py` — Unit and API tests (`20 passed`)
- `docs/` — Final 10-slide Idea Submission & Pitch Deck PDFs plus empty-state UI screenshots embedded above
- `pyproject.toml`, `vercel.json`, `.vercelignore`, `requirements.txt` — Pinned minimal dependencies (`fastapi`, `uvicorn`, `pandas`, `numpy`, `plotly`, `reportlab`, `pillow`, `python-multipart`, `streamlit`, `pytest`) & Vercel deployment config

## 4. Setup and Run

With the web dependencies installed on Windows, double-click **Start Speedwise.cmd** to launch and open [http://127.0.0.1:8001/](http://127.0.0.1:8001/) automatically. Keep the server running for analysis, CSV validation, and PDF export.

```powershell
# 1. Create virtual environment & install pinned minimal dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Run automated tests
.\.venv\Scripts\pytest.exe -v

# 3a. Launch the web field instrument locally
.\.venv\Scripts\python.exe -m uvicorn api.index:app --host 127.0.0.1 --port 8001

# 3b. Or launch the local Streamlit fallback UI
.\.venv\Scripts\streamlit.exe run app.py
```

### Adding Real Field Data & Verified SoR Rates

1. **Observed speed logs:** Time real vehicles in the **Stopwatch** (or enter fixed-frame video timestamps), export Excel via **Save or load observations as a spreadsheet → Export stopwatch Excel (.xlsx)**, or copy `data/observed/template_speed_trap.csv` to `stretch_a_observed.csv` (see [README_SCHEMA.md](data/observed/README_SCHEMA.md)). Both `.xlsx` and `.csv` can be re-imported directly.
2. **State SoR unit rates:** Download the official Gujarat R&B (or any state PWD/PMGSY) SoR PDF. Fill `capital_inr`, `annual_om_inr`, `replacement_years`, `replacement_inr`, `source_doc`, `source_page_or_item`, `effective_date`, and tick `verified_flag` either inside **Cost → Advanced BoQ & SoR** or in a copy of `data/sourced/sor_rates_template.csv`.
3. **MoRTH baseline:** Populate `data/sourced/morth_baseline_schema.csv` strictly with rows copied directly from official MoRTH *Road Accidents in India* PDFs/CSVs including `year`, `table_ref`, and `url`.

## 5. Data or Components (Attribution — Rule 01)

| Asset / Reference | Status / Provenance | Source / License | Cost |
| --- | --- | --- | --- |
| `data/observed/` | **0 shipped records** (header-only template) | User-collected field/video trap logs | ₹0 |
| `data/sourced/irc99_treatments.csv` | `SOURCED` (**PDF-verified verbatim** against official PDFs: `IRC:99-2018` Cl. 2.3.3.3 p.9, 2.3.3.4 p.10, 2.4.2 p.16, 3.1.1.1/Table 3.1 p.21, Table 3.2 p.21, 3.1.3 p.25, 3.6.4 p.30; `IRC:35-2015` Cl. 2.2 p.4, 4.5 p.17, Sec 5 pp.24-25/31, 11.1-11.3 p.71, Tables 15.1-15.3 p.96, 16.1 p.97; `IRC:67-2012` Cl. 6.9 p.19 & 12.4 p.23; `IRC:103-2022` Table 3 p.20, Cl. 6.7.1 pp.23-25, Sec 7 p.34, Sec 11 pp.37-38, Sec 13 p.40, Annx. 2 pp.45-48, Annx. 6 p.61) | Indian Roads Congress & MoRTH (PDFs NOT committed to repo due to copyright) | Standard purchase / public circulars |
| `data/sourced/official_references_verified.csv` | `VERIFIED_ON_GOV_IN_PORTAL` / `VERIFIED_IN_OFFICIAL_GOV_PDF` / `VERIFIED_IN_OFFICIAL_IRC_PDF` (direct `cpwd.gov.in` DSR 2023/2025 PDFs, Delhi PAR-2025 BCI OMs `97/101/111`, `morth.gov.in` 2023/2024/2025 PDFs, & PDF-verified IRC warranty/service-life clauses) | `cpwd.gov.in`, `morth.gov.in` & official IRC PDFs | Public / standard purchase |
| `data/sourced/cpwd_dsr_road_safety_rates.csv` | `SOURCED` (18 items from QuickBoQ mirror, codes/units/base prices checked against CPWD DSR PDFs; O&M/replacement `NOT_IN_DSR_ENTER_VERIFIED_ESTIMATE`; verify amendments & Cost Index before tendering) | CPWD DSR Civil 2023 Ch.16 & Electrical 2025 Ch.8/12 | Public schedule |
| `data/sourced/morth_baseline_2023_2024.csv` | Exact `verification_status` preserved per row (`SOURCED_CROSSCHECKED_VERIFY_EXACT_TABLE_NO_IN_PDF`, `DERIVED_FROM_SOURCED`, `SOURCED_SECONDARY_VERIFY_AGAINST_PDF`). Aggregate 2023/2024 totals (`4,80,583` / `4,87,707` crashes; `1,72,890` / `1,77,175` deaths) align with **Table 1.1**; `64,772` NH fatalities (`36.6%`), `70.8%` rural, `70.3%` over-speeding, `46.2%` 2W, `20.6%` pedestrian, `66.1%` ages 18–45 corroborated on `morth.gov.in` & `coers.iitm.ac.in`. | MoRTH *Road Accidents in India* (2023 & 2024), https://morth.gov.in/road-accident-in-india | Public |
| `data/sourced/sor_rates_template.csv` | `SOURCED` schema, **0 pre-filled ₹ prices** (`PENDING_VERIFICATION`) | Swappable official State R&B / PWD / PMGSY SoR PDF | Public PDF |
| `data/sourced/kolkata_webel_more_zenodo_11235335.csv` | `SOURCED` (**299 real 1Hz GNSS probe rows**, `92` linked trajectory passes, `0` errors; urban arterial Webel More, Salt Lake Sector V, Kolkata — mapped to `NH` / `Footpath/Setback` to fit enum gate; loadable via 1-click button in Stopwatch & Corridor) | Subhrasankha Dey — Zenodo [`10.5281/zenodo.11235335`](https://doi.org/10.5281/zenodo.11235335) (**CC BY 4.0**) · [GitHub source repo](https://github.com/aceacedey/Kolkata_Data_PMC_paper_TrafficCountEstimationUsingCrowdSourcedTrajectory) (note: repo also contains additional leader-follower `LFdata/` pairs, signal timings, and ground-truth count/headway CSVs) | ₹0 |
| `data/sourced/morth_baseline_schema.csv` | **0 pre-filled rows** (schema-only until copied from official PDF) | MoRTH *Road Accidents in India* (`morth.gov.in` / `data.gov.in` / `dataful.in`) | Public |
| `data/sourced/literature_constants.csv` | `SOURCED` peer-reviewed constants | Lamm, Psarianos & Mailaender (1999); Nilsson (2004); Elvik (2009, TØI 1034/2009; 2013); Rosén & Sander (2009, DOI `10.1016/j.aap.2009.02.002`) | Open / journal |
| `public/roads.js` | Original non-dimensioned axonometric concept illustrations (`T1`–`T9`) | Authored for Speedwise; references `IRC:99-2018`, `IRC:35-2015`, `IRC:67-2012`, MoRTH circular / Manual Sec. 9 | Original |
| `public/cities.json` | Offline Indian cities autocomplete & nearest-town fallback | Filtered GeoNames `cities1000` extract (CC BY 4.0) | ₹0 |
| Live reverse geocoding (optional) | Queried only on explicit **Detect my location** / **Find nearby roads** click | OpenStreetMap Nominatim / Photon (`© OpenStreetMap contributors`, ODbL) | Public rate-limited |
| `public/expressway.jpg` | Decorative opening image (excluded from survey evidence) | Ridham Nagralawala, *Ahmedabad–Vadodara Expressway, India (2015)*, Wikimedia Commons (CC0) | ₹0 |
| `public/public-sans.woff2` | Locally bundled UI typeface (`public-sans-LICENSE.txt`) | Public Sans (SIL Open Font License 1.1) | ₹0 |
| Software stack | Open-source | Python, FastAPI, Uvicorn, Streamlit, Pandas, NumPy, Plotly, ReportLab, Pillow, Pytest (zero JS build/CDN dependencies) | ₹0 |

## 6. Results & Honest Limitations

- **Field Survey Results:** `0` shipped self-recorded field logs (`data/observed/` stays empty by design). For live reviewer verification, the repo includes the attributed real **Kolkata Zenodo `10.5281/zenodo.11235335`** car-probe trajectory benchmark (`n = 299` rows, `92` linked passes; `V85`: Upstream `43.8` → Gateway `38.4` → Core `32.3` → Exit `19.7 km/h`; Night/Glare `209/299` = `69.9%`; `0` validation errors, max `|(50/Δt)×3.6 − speed_kmh| = 0.0499`).
- **Automated Verification (`pytest -v`):** **`20 passed`** (`tests/test_engine.py` + `tests/test_api.py`; covers Excel `.xlsx` exports & round-trip reads, EXIF GPS verification/blocking, SHA-256 demo-photo allowlist, Kolkata Zenodo endpoint, and `/api/visit` no-op safety using inline test-only fixtures).
- **Browser & Visual Checks:** Verified in headless Chromium (desktop `1366×840`, `1280×800`, mobile `390×844`, narrow `320×568`) across GPS auto-fill / offline fallback (Nominatim/Photon mocked in automated runs to respect public rate limits), all 3 chainage modes & smart tape-reset switch, Indian unit conversions (`m`, `km`, `km+m`, `hm`, `cm`, `ft`, `yd`, `20 m`/`30 m` metric chains, Gunter’s & engineering chains), blank/highlighted stopwatch gating, gliding pill animations on top nav / mobile bottom dock / segmented controls, `T1`–`T9` modals + highlight toggle, Report photo-first / bottom-export layout, and zero JS/console errors or horizontal overflow.
- **Where It Fails / Degrades:**
  - **At Night:** Headlight glare widens manual timing error beyond `±0.2 s`; unlit physical deflections become crash traps; worn paint loses retroreflectivity.
  - **In Rain / Monsoon:** Wet thermoplastic markings and rumble strips lower 2W friction; blocked cross-drainage turns speed tables into ponding hazards.
  - **On Rural Roads:** Unpaved/eroded shoulders allow off-road bypassing of humps/chicanes; stray cattle and seasonal agricultural traffic skew short surveys; unreliable grid power/internet.
  - **Public Geocoder Limits:** Public Nominatim/Photon endpoints are rate-limited and may lack names/refs for small rural roads; the app falls back to the bundled offline city list and manual field ID entry.
- **Post-Pilot Upkeep:** Annual inspection of bituminous humps/tables, sign face washing before monsoon, anti-skid thermoplastic re-striping cycle, solar stud/battery replacement, and drainage scupper clearing (tracked via the 5-year lifecycle formula).

## 7. Demo and Pitch Links

- **GitHub Repository:** https://github.com/taccoBlade/speedwise
- **Live Web App:** https://speedwise-India.vercel.app
- **2-Minute Demo Video URL:** `[ADD UNLISTED / PUBLIC VIDEO LINK]`
- **Idea Submission (10-slide 16:9 PDF):** [docs/SPEEDWISE_Idea_Submission.pdf](docs/SPEEDWISE_Idea_Submission.pdf)
- **Pitch Deck (10-slide 16:9 PDF):** [docs/SPEEDWISE_Pitch_Deck.pdf](docs/SPEEDWISE_Pitch_Deck.pdf)
- **Privacy note:** Survey details and readings stay in the user’s browser (`localStorage`). Optional `POST /api/visit` sends only anonymous coarse region (`city, region, country` from Vercel edge headers + IST timestamp — zero names, IPs, or form data) and stays completely disabled unless `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set in server environment variables.

## 8. Team

| Member | Affiliation | Role |
| --- | --- | --- |
| **Saumya Parekh** | Pandit Deendayal Energy University (Civil Engineering) | Co-Creator — Civil Domain, Data & Web Systems |
| **Nikhil Chhatwani** | L.D. College of Engineering (Civil Engineering) | Co-Creator — Civil Domain, Concept & IRC Standards |
