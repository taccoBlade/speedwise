(() => {
  "use strict";

  const SESSION_KEY = "speedwise_session_logs_v1";
  const SETUP_KEY = "speedwise_setup_v1";
  const EXPORT_COLS = [
    "record_id", "timestamp_iso", "stretch_name", "road_class", "chainage_or_gps",
    "zone", "direction", "vehicle_class", "trap_length_m", "delta_t_s",
    "speed_kmh", "v_low_kmh", "v_high_kmh", "error_pct",
    "light_weather", "vantage", "video_or_photo_ref", "notes", "provenance", "run_id",
  ];
  const ZONE_TX_MAP = {
    "Upstream": ["T4", "T5", "T7"],
    "Gateway": ["T4", "T5", "T6", "T9"],
    "Settlement Core": ["T1", "T2", "T3", "T6", "T8", "T9"],
    "Exit": ["T5", "T9"],
  };
  const COST_TX_ORDER = ["T5", "T4", "T6", "T9", "T3", "T8", "T7"];
  const WEATHER_COLORS = {
    "Day/Clear": "#0F5132",
    "Night/Glare": "#102e50",
    "Rain/Wet": "#1D3557",
    "Fog": "#7C4A03",
  };
  const CLASS_SHORT = {
    "Car/SUV": "Car/SUV",
    "2W": "2W",
    "HGV/Bus": "HGV/Bus",
    "Agri/3W/Cycle": "Agri/3W",
  };

  const state = {
    boot: null,
    activeTab: null,
    sessionLogs: loadJson(SESSION_KEY, []),
    setup: loadJson(SETUP_KEY, {}),
    primaryCsvRows: [],
    primaryCsvName: "",
    primaryErrors: [],
    primaryWarnings: [],
    primaryFlagged: 0,
    compRows: [],
    compName: "",
    compErrors: [],

    // Stopwatch runtime
    vehicleClass: "Car/SUV",
    swExplicit: false,
    run: null,
    marks: [],
    method: "marks",
    unit: "m",
    diagSeq: 0,
    costSeq: 0,
    impactSeq: 0,
    running: false,
    runStartPerf: 0,
    rafId: null,
    lastReading: null,

    // Corridor filters
    corrDir: "All",
    corrClass: "All",

    // Treatments filter
    txFilter: "All",

    // Cost state
    dsrRows: [],
    sorRows: [],
    boqRows: [],
    boqSummary: null,

    // Cached API responses
    lastDiag: null,
    lastScreen: null,
    rateFile: "",
    photos: [],

    // Timers & guards
    dsrTimer: null,
    toastTimer: null,
    refreshSeq: 0,
  };

  if (!Array.isArray(state.sessionLogs)) state.sessionLogs = [];
  if (state.sessionLogs.length) {
    state.lastReading = state.sessionLogs[state.sessionLogs.length - 1];
  }

  /* =========================================================================
     Helpers & Persistence
     ========================================================================= */
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

  const slug = (s) => (String(s || "").trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "") || "stretch");
  const numOrNull = (v) => {
    if (v === "" || v === null || v === undefined) return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };
  const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));

  function loadJson(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }
  function saveJson(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch { alert("Browser storage is full or blocked. Export an Excel backup before closing the page."); }
  }

  function fmtInd(val, dec = 0) {
    if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
    const num = Number(val);
    const neg = num < 0;
    const parts = Math.abs(num).toFixed(dec).split(".");
    let ip = parts[0];
    if (ip.length > 3) {
      const tail = ip.slice(-3);
      let head = ip.slice(0, -3);
      const grp = [];
      while (head.length > 2) { grp.unshift(head.slice(-2)); head = head.slice(0, -2); }
      if (head) grp.unshift(head);
      ip = grp.join(",") + "," + tail;
    }
    return (neg ? "-" : "") + ip + (dec > 0 ? "." + parts[1] : "");
  }

  const fmtInr = (val, dec = 0) => (val === null || val === undefined || !Number.isFinite(Number(val)))
    ? "TBD"
    : `${Number(val) < 0 ? "-" : ""}₹${fmtInd(Math.abs(Number(val)), dec)}`;

  function statusTag(status) {
    const map = {
      "OBSERVED": "t-obs",
      "SOURCED": "t-src",
      "DERIVED": "t-der",
      "ASSUMPTION": "t-asm",
      "ELIGIBLE": "t-ok",
      "CONDITIONAL": "t-amb",
      "RED CARD": "t-red",
      "VETOED": "t-red",
    };
    const label = status === "RED CARD" ? "Vetoed" : status;
    return `<span class="tag ${map[status] || "t-der"}">${esc(label)}</span>`;
  }

  function nextRecordId() {
    let maxN = 0;
    for (const r of state.sessionLogs) {
      const m = /^OBS-(\d+)$/.exec(String(r.record_id || ""));
      if (m) maxN = Math.max(maxN, Number(m[1]));
    }
    return `OBS-${String(maxN + 1).padStart(3, "0")}`;
  }

  // Exact mirror of engine.compute_trap_speed so stopwatch stop works instantly even offline.
  function computeTrapSpeedLocal(trapLengthM, deltaTS, errS = 0.2) {
    const d = Number(trapLengthM);
    const dt = Number(deltaTS);
    const err = Number(errS);
    if (!Number.isFinite(d) || d <= 0) throw new Error("Trap distance must be greater than 0 m.");
    if (!Number.isFinite(dt) || dt <= 0) throw new Error("Elapsed time Δt must be greater than 0 s.");
    const speed = (d / dt) * 3.6;
    const vLow = (d / (dt + err)) * 3.6;
    let vHigh = null;
    let errPct = null;
    let highUnc = false;
    if (dt > err) {
      vHigh = (d / (dt - err)) * 3.6;
      const maxDev = Math.max(Math.abs(vHigh - speed), Math.abs(speed - vLow));
      errPct = (maxDev / speed) * 100.0;
    } else {
      highUnc = true;
    }
    const shortWarn = d < 50.0 && speed > 70.0;
    const parts = [];
    if (shortWarn) {
      parts.push(`Speed ${speed.toFixed(1)} km/h exceeds 70 km/h on a ${d.toFixed(0)} m trap; widen to 50 m+ to lower ±${err.toFixed(1)} s timing error.`);
    }
    if (highUnc) {
      parts.push(`Elapsed time (${dt.toFixed(3)} s) is ≤ ±${err.toFixed(1)} s reaction bound; upper speed bound is unbounded.`);
    }
    const outlier = speed > 180.0 || speed < 2.0;
    return {
      speed_kmh: Math.round(speed * 100) / 100,
      v_low_kmh: Math.round(vLow * 100) / 100,
      v_high_kmh: vHigh !== null ? Math.round(vHigh * 100) / 100 : null,
      error_pct: errPct !== null ? Math.round(errPct * 100) / 100 : null,
      trap_too_short: shortWarn,
      high_uncertainty_dt: highUnc,
      outlier_flag: outlier,
      trap_warning: parts.join(" "),
    };
  }

  function parseTimestampSec(str) {
    const s = String(str || "").trim();
    if (!s) return null;
    if (/^\d+(\.\d+)?$/.test(s)) return Number(s);
    if (!/^(?:\d+:)?\d+:[0-5]?\d(?:\.\d+)?$/.test(s)) return null;
    const parts = s.split(":").map((p) => Number(p));
    if (parts.length === 3 && parts[1] >= 60) return null;
    if (parts.some((n) => !Number.isFinite(n) || n < 0)) return null;
    if (parts.length === 2) return parts[0] * 60 + parts[1];
    if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
    return null;
  }

  function downloadBlob(content, filename, mime) {
    const blob = content instanceof Blob ? content : new Blob([content], { type: mime });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 120);
  }

  async function downloadXlsx(payload, fallbackName) {
    try {
      const res = await fetch("/api/export-xlsx", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        let detail = `HTTP ${res.status}`;
        try { const j = await res.json(); detail = j.detail || detail; } catch {}
        throw new Error(detail);
      }
      const blob = await res.blob();
      const cd = res.headers.get("content-disposition") || "";
      const match = cd.match(/filename="([^"]+)"/);
      downloadBlob(blob, match ? match[1] : fallbackName, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
    } catch (err) {
      showBanner(`Excel export failed: ${err.message}`);
    }
  }

  function showBanner(msg) {
    const b = $("globalBanner");
    if (!msg) { b.classList.add("hidden"); $("globalBannerMsg").textContent = ""; return; }
    $("globalBannerMsg").textContent = msg;
    b.classList.remove("hidden");
  }
  function setOffline(isOff) {
    $("offlineNotice").classList.toggle("hidden", !isOff);
  }

  function showToast(msg, variant = "ok") {
    const el = $("swToast");
    el.textContent = msg;
    el.className = `toast${variant === "undo" ? " toast-undo" : ""}`;
    el.classList.remove("hidden");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => el.classList.add("hidden"), 4200);
  }

  async function apiJson(url, body = null) {
    const opts = body === null
      ? { method: "GET" }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    let res;
    try {
      res = await fetch(url, opts);
    } catch {
      setOffline(true);
      throw new Error("Could not reach SPEEDWISE API. Check your connection or local server.");
    }
    setOffline(false);
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try { const j = await res.json(); detail = j.detail || detail; } catch {}
      throw new Error(detail);
    }
    return res.json();
  }

  function fillSelect(el, opts, value) {
    el.innerHTML = opts.map((o) => `<option value="${esc(o)}"${o === value ? " selected" : ""}>${esc(o)}</option>`).join("");
  }

  const checks = {
    ctxLighting: "lighting_present", ctxDrainage: "cross_drainage_ok",
    ctxBypass: "unpaved_shoulder_bypass", ctxWet: "surface_wet_monsoon",
    ctxCurve: "approach_on_curve", ctxWidth7m: "carriageway_width_ok_7m", ctxGrid: "grid_power_available",
  };
  const zoneName = z => z === "Settlement Core" ? "Core" : z;
  const zones = () => state.boot.constants.zones;
  const reverse = () => $("swDirection").value === "Departure";
  const route = () => reverse() ? [...zones()].reverse() : zones();
  const metres = n => Math.round(n * 1000) / 1000;
  const span = (marks, i) => metres(Math.abs(marks[i + 1] - marks[i]));
  const rangeText = marks => `${marks[0]} – ${marks[4]} m`;
  function segment(zone) {
    const i = zones().indexOf(zone);
    const marks = state.marks;
    const pair = [marks[i], marks[i + 1]];
    if (reverse()) pair.reverse();
    return { zone, from: pair[0], to: pair[1], length: span(marks, i) };
  }

  // Place names fall back locally when offline. Explicit detect/lookup may query OpenStreetMap.
  let cities = [];
  let pin = null, gpsRequest = 0, roadRequest;
  let autoPlace = "", autoStretch = "", autoRoadClass = "";
  const ROAD_CLASS_LABELS = {
    NH: "NH — National Highway",
    SH: "SH — State Highway",
    ODR: "ODR — Other District / MDR",
    PMGSY: "PMGSY — Rural / Village Road",
  };
  const ROAD_CLASS_DEFAULT_HINT = "Sets allowed treatments (e.g. no speed humps on NH).";
  const formatPin = p => p ? `${p.lat.toFixed(6)}, ${p.lon.toFixed(6)} · ±${Math.ceil(p.accuracy)} m` : "";
  function updateRoadClassHint(custom = "") {
    const el = $("roadClassHint");
    if (!el) return;
    if (custom) { el.textContent = custom; return; }
    const cls = $("ctxRoadClass").value;
    const notes = {
      NH: "National Highway — speed humps & abrupt chicanes are vetoed.",
      SH: "State Highway — verify design speed and MoRTH/IRC rules.",
      ODR: "District road (ODR/MDR) — verify carriageway width and HGV share.",
      PMGSY: "Rural / village road — verify surface, drainage and pedestrian demand.",
    };
    el.textContent = notes[cls] || ROAD_CLASS_DEFAULT_HINT;
  }
  function inferRoadClass({ ref = "", network = "", highway = "" } = {}) {
    const r = String(ref || "").toUpperCase().replace(/\s+/g, " ");
    const net = String(network || "").toUpperCase();
    const hw = String(highway || "").toLowerCase();
    if (/\b(?:NH|NE)[-\s]?\d/.test(r) || net.includes("IN:NH")) return { cls: "NH", sure: true };
    if (/\bSH[-\s]?\d/.test(r) || net.includes("IN:SH")) return { cls: "SH", sure: true };
    if (/\b(?:ODR|MDR)[-\s]?\d/.test(r)) return { cls: "ODR", sure: true };
    if (/\bPMGSY\b/.test(r)) return { cls: "PMGSY", sure: true };
    if (["motorway", "motorway_link", "trunk", "trunk_link"].includes(hw)) return { cls: "NH", sure: false };
    if (["primary", "primary_link"].includes(hw)) return { cls: "SH", sure: false };
    if (["secondary", "secondary_link", "tertiary", "tertiary_link"].includes(hw)) return { cls: "ODR", sure: false };
    return { cls: "", sure: false, local: ["unclassified", "residential", "living_street", "service", "track"].includes(hw) };
  }
  function extractPlaceFromNominatim(data) {
    const a = data?.address || {};
    const locality = a.village || a.hamlet || a.town || a.city || a.municipality || a.suburb || a.neighbourhood || a.city_district || a.county || a.state_district || "";
    const stateName = a.state || "";
    if (locality && stateName && !locality.toLowerCase().includes(stateName.toLowerCase())) {
      return `${locality}, ${stateName}`.slice(0, 100);
    }
    if (locality) return locality.slice(0, 100);
    const district = a.state_district || a.county || "";
    if (district && stateName) return `${district}, ${stateName}`.slice(0, 100);
    if (a.road) return `${a.road}${stateName ? ", " + stateName : ""}`.slice(0, 100);
    if (data?.name) return String(data.name).slice(0, 100);
    return "";
  }
  function extractRoadFromNominatim(data) {
    const a = data?.address || {};
    const ext = data?.extratags || {};
    const isRoad = data?.category === "highway" || Boolean(a.road);
    const ref = (ext.ref || (a.road && /^(?:NH|NE|SH|MDR|ODR)[-\s]?\d+/i.test(a.road) ? a.road : "") || "").trim();
    const roadName = (a.road || (data?.category === "highway" ? data?.name : "") || "").trim();
    let label = "";
    if (ref && roadName && !roadName.toLowerCase().includes(ref.toLowerCase())) label = `${ref} · ${roadName}`;
    else label = ref || roadName;
    const hw = data?.category === "highway" ? data?.type : "";
    const inferred = isRoad ? inferRoadClass({ ref, network: ext.network, highway: hw }) : { cls: "", sure: false };
    return { label: label.slice(0, 65), ref, roadName, highway: hw, inferred };
  }
  function extractFromPhoton(data) {
    const feats = Array.isArray(data?.features) ? data.features : [];
    let place = "";
    const roads = [];
    for (const f of feats) {
      const p = f?.properties || {};
      if (!place) {
        const loc = p.village || p.town || p.city || p.locality || p.district || p.county || "";
        if (loc) place = `${loc}${p.state && !loc.toLowerCase().includes(p.state.toLowerCase()) ? ", " + p.state : ""}`.slice(0, 100);
      }
      if (p.osm_key === "highway" || p.street || p.type === "street") {
        const ref = (p.ref || "").trim();
        const nm = (p.name || p.street || "").trim();
        const label = ref && nm && !nm.toLowerCase().includes(ref.toLowerCase()) ? `${ref} · ${nm}` : (ref || nm);
        if (label) {
          roads.push({
            label: label.slice(0, 65),
            highway: p.osm_value || "",
            inferred: inferRoadClass({ ref, highway: p.osm_value || "" }),
          });
        }
      }
    }
    const seen = new Set();
    const uniqueRoads = roads.filter(r => {
      const k = r.label.toLowerCase();
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
    return { place, roads: uniqueRoads };
  }
  async function reverseGeocode(lat, lon, signal) {
    try {
      const params = new URLSearchParams({
        format: "jsonv2", lat, lon, zoom: "18", addressdetails: "1", extratags: "1", "accept-language": "en",
      });
      const res = await fetch("https://nominatim.openstreetmap.org/reverse?" + params, { signal, referrerPolicy: "no-referrer" });
      if (res.ok) {
        const data = await res.json();
        const place = extractPlaceFromNominatim(data);
        const road = extractRoadFromNominatim(data);
        if (place || road.label) {
          return { source: "OpenStreetMap", place, roads: road.label ? [road] : [] };
        }
      }
    } catch (e) {
      if (signal?.aborted) throw e;
    }
    const params = new URLSearchParams({ lat, lon, limit: "10", lang: "en", radius: "0.5" });
    const res = await fetch("https://photon.komoot.io/reverse?" + params, { signal, referrerPolicy: "no-referrer" });
    if (!res.ok) throw new Error("Geocoder failed");
    const data = await res.json();
    const parsed = extractFromPhoton(data);
    return { source: "OpenStreetMap (Photon)", place: parsed.place, roads: parsed.roads };
  }
  function nearestOfflineCity(lat, lon) {
    if (!cities.length) return null;
    const scale = Math.cos(lat * Math.PI / 180);
    const dist = c => Math.hypot(c[2] - lat, (c[3] - lon) * scale) * 111.2;
    const nearest = cities.reduce((a, c) => !a || dist(c) < dist(a) ? c : a, null);
    return nearest ? { name: nearest.slice(0, 2).join(", "), km: dist(nearest) } : null;
  }
  function applyDetectedDetails(msg, result, lat, lon, accuracy) {
    const notes = [];
    let place = result?.place || "";
    let sourceLabel = result?.source || "";
    let offlineDist = null;
    if (!place) {
      const nearest = nearestOfflineCity(lat, lon);
      if (nearest && nearest.km < 50) {
        place = nearest.name;
        offlineDist = nearest.km;
        sourceLabel = "nearest town in bundled list";
      }
    }
    if (place) {
      const locInput = $("ctxLocation");
      const current = locInput.value.trim();
      if (!current || current === autoPlace) {
        locInput.value = place;
        autoPlace = place;
        notes.push(offlineDist != null
          ? `Location set to ${place} (~${Math.round(offlineDist)} km away — edit if you are in a village or junction).`
          : `Location set to ${place} (${sourceLabel}).`);
      } else if (current !== place) {
        const replaceBtn = document.createElement("button");
        replaceBtn.type = "button";
        replaceBtn.className = "text-link";
        replaceBtn.textContent = `Use detected: ${place}`;
        replaceBtn.onclick = () => { locInput.value = place; autoPlace = place; replaceBtn.remove(); };
        msg.append(replaceBtn, " ");
      }
    } else {
      notes.push("Could not find a place name for this pin — type the village, city or junction.");
    }
    const topRoad = result?.roads?.[0];
    if (topRoad?.label) {
      const stretchInput = $("tStretch");
      const curStretch = stretchInput.value.trim();
      if (!curStretch || curStretch === autoStretch) {
        stretchInput.value = topRoad.label;
        autoStretch = topRoad.label;
        notes.push(`Road suggested: ${topRoad.label} (verify against sign / project ID).`);
      }
    }
    const inf = topRoad?.inferred;
    if (inf?.cls) {
      const clsSelect = $("ctxRoadClass");
      if (!clsSelect.value || clsSelect.value === autoRoadClass) {
        clsSelect.value = inf.cls;
        autoRoadClass = inf.cls;
        updateRoadClassHint(inf.sure
          ? `Detected ${inf.cls} from road ref — verify against records.`
          : `Suggested ${inf.cls} from OpenStreetMap — verify on site.`);
      }
    } else if (inf?.local && !$("ctxRoadClass").value) {
      updateRoadClassHint("Local road detected — choose ODR or PMGSY from records.");
    }
    if (accuracy > 100) notes.push("Position is approximate (>" + Math.ceil(accuracy) + " m). Verify the pin if needed.");
    msg.append(document.createTextNode(notes.join(" ")));
  }
  function citySuggestions(input) {
    const menu = document.createElement("div");
    menu.id = input.id + "Options";
    menu.className = "location-menu";
    menu.setAttribute("role","listbox");
    menu.setAttribute("aria-label","Indian cities and towns");
    menu.popover = "manual";
    (input.closest("dialog") || document.body).append(menu);
    input.autocomplete = "off";
    input.setAttribute("role","combobox");
    input.setAttribute("aria-autocomplete","list");
    input.setAttribute("aria-controls",menu.id);
    input.setAttribute("aria-expanded","false");
    let found = [], index = -1;
    function close() {
      if (menu.matches(":popover-open")) menu.hidePopover();
      input.setAttribute("aria-expanded","false");
      input.removeAttribute("aria-activedescendant");
      index = -1;
    }
    function position() {
      if (!menu.matches(":popover-open")) return;
      const r = input.getBoundingClientRect();
      const h = window.visualViewport?.height || innerHeight;
      const above = h - r.bottom < 208 && r.top > h-r.bottom;
      menu.style.width = r.width+"px";
      menu.style.left = r.left+"px";
      menu.style.maxHeight = Math.min(244, Math.max(90, (above ? r.top : h-r.bottom) - 16))+"px";
      menu.style.top = (above ? r.top - menu.offsetHeight - 5 : r.bottom + 5)+"px";
    }
    function choose(i) {
      if (!found[i]) return;
      const [city, region] = found[i];
      input.value = city === region || !region ? city : city+", "+region;
      close();
      input.dispatchEvent(new Event("change",{bubbles:true}));
    }
    function search() {
      const q = input.value.toLowerCase().trim();
      if (!q || !cities.length) return close();
      const aliases = {bangalore:"bengaluru",bombay:"mumbai",madras:"chennai",calcutta:"kolkata",baroda:"vadodara"};
      const term = aliases[q] || q;
      found = cities.filter(([name]) => name.toLowerCase().startsWith(term)).slice(0,6);
      if (!found.length) return close();
      index = -1;
      input.removeAttribute("aria-activedescendant");
      menu.innerHTML = found.map(([name,region],i) => `<div role="option" id="${input.id}Choice${i}" data-place="${i}" aria-selected="false"><b>${esc(name)}</b><small>${esc(region)}</small></div>`).join("");
      if (!menu.matches(":popover-open")) menu.showPopover();
      input.setAttribute("aria-expanded","true");
      position();
    }
    input.addEventListener("input",search);
    input.addEventListener("focus",search);
    input.addEventListener("blur",close);
    menu.addEventListener("mousedown",e=>e.preventDefault());
    menu.onclick = e=>choose(Number(e.target.closest("[data-place]")?.dataset.place));
    input.addEventListener("keydown", e => {
      if (!menu.matches(":popover-open")) return;
      if (e.key === "Escape") { e.preventDefault(); close(); }
      if (e.key === "Enter" && index >= 0) { e.preventDefault(); choose(index); }
      if (!["ArrowDown","ArrowUp"].includes(e.key)) return;
      e.preventDefault();
      index = (index < 0 ? (e.key === "ArrowDown" ? 0 : found.length-1) :
        (index + (e.key === "ArrowDown" ? 1 : -1) + found.length) % found.length);
      [...menu.children].forEach((el,i) => el.setAttribute("aria-selected",i===index));
      input.setAttribute("aria-activedescendant",menu.children[index].id);
      menu.children[index].scrollIntoView({block:"nearest"});
    });
    window.addEventListener("scroll",position,true);
    window.addEventListener("resize",position);
    window.visualViewport?.addEventListener("resize",position);
  }

  function setPin(value) {
    roadRequest?.abort();
    gpsRequest++;
    pin = value;
    $("detectGps").disabled = $("lookupRoad").disabled = false;
    $("gpsMessage").textContent = $("roadResults").textContent = "";
    $("gpsBox").hidden = !pin;
    $("gpsPosition").textContent = formatPin(pin);
    if (pin) $("mapLink").href = `https://www.openstreetmap.org/?mlat=${pin.lat}&mlon=${pin.lon}#map=18/${pin.lat}/${pin.lon}`;
    if ($("phGps")) $("phGps").placeholder = pin ? `Auto from photo EXIF (pin: ${formatPin(pin)})` : "Auto from photo EXIF";
    if (state.photos.length && $("photosGrid")) renderPhotos();
  }

  function triggerDetectGps() {
    const msg = $("gpsMessage"), request = ++gpsRequest;
    if (!navigator.geolocation) { msg.textContent="Location is unavailable. Type the survey location instead."; return; }
    msg.textContent = "Finding your position…";
    $("detectGps").disabled = true;
    navigator.geolocation.getCurrentPosition(async ({coords})=>{
      if (request !== gpsRequest) return;
      const {latitude:lat, longitude:lon, accuracy} = coords;
      setPin({lat,lon,accuracy});
      const activeReq = gpsRequest;
      $("detectGps").disabled = true;
      const activeMsg = $("gpsMessage");
      activeMsg.textContent = "Looking up village, road and class…";
      roadRequest?.abort();
      const controller = roadRequest = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 10000);
      let result = null;
      try {
        result = await reverseGeocode(lat, lon, controller.signal);
      } catch {
        result = null;
      } finally {
        clearTimeout(timeout);
      }
      if (activeReq !== gpsRequest) return;
      activeMsg.textContent = "";
      applyDetectedDetails(activeMsg, result, lat, lon, accuracy);
      $("detectGps").disabled = false;
    }, err=>{
      if (request !== gpsRequest) return;
      $("detectGps").disabled=false;
      msg.textContent=(err.code===1 ? "Location permission denied." : "Could not get a location fix.")+" Type the site manually or enable location and retry.";
    },{enableHighAccuracy:true, maximumAge:0, timeout:16000});
  }

  function autoDetectGpsIfGranted() {
    if (pin || $("ctxLocation").value.trim() || !navigator.permissions?.query) return;
    navigator.permissions.query({ name: "geolocation" }).then((st) => {
      if (st.state === "granted" && !pin && !$("ctxLocation").value.trim() && !$("surveyForm").hidden) {
        triggerDetectGps();
      }
    }).catch(() => {});
  }

  function bindPlaces() {
    fetch("/cities.json").then(r=>r.json()).then(data=>{ cities=data; }).catch(()=>{ cities=[]; });
    if ("showPopover" in HTMLElement.prototype) {
      for (const id of ["office","ctxLocation","profileCity"]) citySuggestions($(id));
    }
    setPin(state.setup.pin || null);
    $("removeGps").onclick = () => setPin(null);
    $("ctxLocation").addEventListener("input", () => { if ($("ctxLocation").value.trim() !== autoPlace) autoPlace = ""; });
    $("tStretch").addEventListener("input", () => { if ($("tStretch").value.trim() !== autoStretch) autoStretch = ""; });
    $("ctxRoadClass").addEventListener("change", () => { autoRoadClass = ""; updateRoadClassHint(); });
    $("detectGps").onclick = triggerDetectGps;
    $("lookupRoad").onclick = async () => {
      if (!pin) return;
      const current = pin, results = $("roadResults");
      roadRequest?.abort();
      const request = roadRequest = new AbortController();
      const timeout = setTimeout(()=>request.abort(),10000);
      $("lookupRoad").disabled=true;
      results.textContent = "Checking nearby roads…";
      try {
        const found = [];
        const seen = new Set();
        const add = r => {
          const k = r.label.toLowerCase();
          if (r.label && !seen.has(k)) { seen.add(k); found.push(r); }
        };
        const [nomRes, photRes] = await Promise.allSettled([
          reverseGeocode(pin.lat, pin.lon, request.signal),
          fetch("https://photon.komoot.io/reverse?" + new URLSearchParams({lat:pin.lat,lon:pin.lon,limit:"10",lang:"en",radius:"0.5"}), {signal:request.signal,referrerPolicy:"no-referrer"}).then(r => r.ok ? r.json() : null).then(extractFromPhoton),
        ]);
        if (pin !== current) return;
        if (nomRes.status === "fulfilled" && nomRes.value?.roads) nomRes.value.roads.forEach(add);
        if (photRes.status === "fulfilled" && photRes.value?.roads) photRes.value.roads.forEach(add);
        results.textContent = found.length
          ? "Tap a nearby road to fill Road / stretch ID (confirm on site): "
          : "No named or numbered road mapped here on OpenStreetMap. Check the milestone or enter your own field ID (e.g. SITE-01).";
        for (const r of found.slice(0, 6)) {
          const b = document.createElement("button");
          b.className="btn btn-outline"; b.type="button";
          b.textContent = r.highway ? `${r.label} (${r.highway.replace(/_/g, " ")})` : r.label;
          b.onclick=()=>{
            $("tStretch").value=r.label.slice(0,65);
            autoStretch = $("tStretch").value;
            if (r.inferred?.cls) {
              $("ctxRoadClass").value = r.inferred.cls;
              autoRoadClass = r.inferred.cls;
              updateRoadClassHint(r.inferred.sure
                ? `Detected ${r.inferred.cls} from road ref — verify against records.`
                : `Suggested ${r.inferred.cls} from OpenStreetMap — verify on site.`);
            }
            $("tStretch").focus();
          };
          results.append(b);
        }
      } catch {
        if (pin === current) results.textContent="Road lookup unavailable. Enter a road name or field ID manually.";
      } finally {
        clearTimeout(timeout);
        if (pin === current) $("lookupRoad").disabled=false;
      }
    };
  }

  function bindProfile() {
    const profile = $("profileDialog");
    const fields = {profileFullName:"soName",profileDesignation:"soDesig",profileCity:"office"};
    $("btnOpenSetup").onclick = () => {
      for (const [edit,original] of Object.entries(fields)) $(edit).value = $(original).value;
      $("profileName").textContent = $("soName").value;
      $("profileInitials").textContent = $("initials").textContent;
      $("profileOffice").textContent = [$("soDesig").value,$("office").value].join(" · ");
      profile.showModal();
    };
    $("profileForm").onsubmit = e => {
      e.preventDefault();
      for (const [edit,original] of Object.entries(fields)) $(original).value = $(edit).value.trim();
      $("soVerified").checked=false;
      saveSetup();
      updateHeaderChrome();
      renderReportSummary();
      profile.close();
      showToast("Engineer profile saved.");
    };
    $("editProfileSurvey").onclick = () => { profile.close(); setupPage(2); };
    $("aboutRoad").onclick = () => $("roadHelp").showModal();
    $("scopeBtn").onclick = () => $("scopeDialog").showModal();
    document.addEventListener("click",e=>{
      if (e.target.closest("[data-glossary]")) $("glossary").showModal();
      if (e.target.closest("[data-rates]")) $("rateDialog").showModal();
      if (e.target.closest("[data-boq-help]")) $("boqHelp").showModal();
    });
  }

  function getContext() {
    const ctx = {
      road_class: $("ctxRoadClass").value,
      location_name: $("ctxLocation").value.trim(),
      stretch_name: $("tStretch").value.trim(),
      chainage_or_gps: rangeText(state.marks),
      boundaries_m: state.marks, gps_position: formatPin(pin),
      hgv_pct: numOrNull($("ctxHgv").value),
      school_ped_demand: $("ctxDemand").value || null,
      confirm_estimate: $("confirmEst").checked && !activePrimaryRows().length,
      approach_v85: numOrNull($("estV85").value),
    };
    for (const [id, key] of Object.entries(checks)) {
      ctx[key] = $(id).value ? $(id).value === "Yes" : null;
    }
    return ctx;
  }

  function saveSetup() {
    state.setup = {
      ...getContext(), method: state.method, unit: state.unit, pin,
      sw_explicit: state.swExplicit, zone: $("swZone").value,
      direction: $("swDirection").value, weather: $("swWeather").value, vantage: $("swVantage").value,
      soName: $("soName").value.trim(), soDesig: $("soDesig").value.trim(),
      office: $("office").value.trim(), soNote: $("soNote").value,
    };
    saveJson(SETUP_KEY, state.setup);
  }

  function restoreSetup() {
    const s = state.setup;
    const c = state.boot.constants;
    $("today").textContent = new Intl.DateTimeFormat("en-IN", { day:"numeric", month:"short", year:"numeric" }).format(new Date());
    fillSelect($("ctxRoadClass"), ["", ...c.road_classes], s.road_class);
    $("ctxRoadClass").options[0].text = "Select road class…";
    for (const opt of $("ctxRoadClass").options) {
      if (ROAD_CLASS_LABELS[opt.value]) opt.text = ROAD_CLASS_LABELS[opt.value];
    }
    updateRoadClassHint();
    fillSelect($("ctxDemand"), ["", ...c.demand_levels], s.school_ped_demand);
    $("ctxDemand").options[0].text = "Unknown";
    for (const [id, key] of Object.entries(checks)) {
      fillSelect($(id), ["", "Yes", "No"], s[key] == null ? "" : s[key] ? "Yes" : "No");
      $(id).options[0].text = "Unknown";
    }
    state.swExplicit = Boolean(s.sw_explicit);
    fillSelect($("swZone"), ["", "All zones", ...zones()], state.swExplicit ? (s.zone || "") : "");
    $("swZone").options[0].text = "Select zone…";
    [...$("swZone").options].slice(1).forEach(opt => {
      opt.text = opt.value === "All zones" ? "All 4 zones" : zoneName(opt.value);
    });
    fillSelect($("swDirection"), ["", ...c.directions], state.swExplicit ? (s.direction || "") : "");
    $("swDirection").options[0].text = "Select direction…";
    fillSelect($("swWeather"), ["", ...c.light_weather_options], state.swExplicit ? (s.weather || "") : "");
    $("swWeather").options[0].text = "Select weather…";
    fillSelect($("swVantage"), ["", ...c.vantages], state.swExplicit ? (s.vantage || "") : "");
    $("swVantage").options[0].text = "Select position…";
    const video = [...$("swVantage").options].find(opt=>opt.value==="Fixed Video Timestamp");
    if (video) video.text="Use recorded video";
    for (const id of ["soName","soDesig","office","soNote"]) $(id).value = s[id] || "";
    $("ctxLocation").value = s.location_name || "";
    $("tStretch").value = s.stretch_name || "";
    $("ctxHgv").value = s.hgv_pct ?? "";
    $("phDate").max = new Date().toLocaleDateString("sv-SE");
    state.unit = UNITS[s.unit] ? s.unit : "m";
    $("chainUnit").value = state.unit;
    setMethod(["marks", "lengths", "zone_lengths"].includes(s.method) ? s.method : "marks", s.boundaries_m);
    checkCount();
    $("toSurvey").disabled = false;
  }

  // Do arithmetic in integer millimetres (or sub-mm rounded cleanly) so adjacent boundaries match.
  const UNITS = {
    m:        { label: "m",    factorMm: 1000,    dec: 3, hint: "in metres" },
    km:       { label: "km",   factorMm: 1000000, dec: 6, hint: "in kilometres" },
    station:  { label: "",     factorMm: 1000,    dec: 3, hint: "as km + m" },
    hm:       { label: "hm",   factorMm: 100000,  dec: 5, hint: "in hectometres (100 m)" },
    cm:       { label: "cm",   factorMm: 10,      dec: 1, hint: "in centimetres" },
    ft:       { label: "ft",   factorMm: 304.8,   dec: 3, hint: "in feet" },
    yd:       { label: "yd",   factorMm: 914.4,   dec: 3, hint: "in yards / gaz (0.9144 m)" },
    chain20:  { label: "ch20", factorMm: 20000,   dec: 4, hint: "in 20 m metric chains" },
    chain30:  { label: "ch30", factorMm: 30000,   dec: 4, hint: "in 30 m metric chains" },
    gunter:   { label: "Gch",  factorMm: 20116.8, dec: 4, hint: "in Gunter’s chains (66 ft)" },
    engchain: { label: "Ech",  factorMm: 30480,   dec: 4, hint: "in engineering chains (100 ft)" },
  };
  const fieldUnit = i => state.unit === "station" && (state.method === "zone_lengths" || (state.method === "lengths" && i > 0)) ? "m" : state.unit;
  function readDistance(raw, i) {
    const v = raw.trim(), u = fieldUnit(i);
    if (!v) return NaN;
    if (u === "station") {
      const match = v.match(/^(?:ch\s*)?(\d+)\s*\+\s*(\d{1,3}(?:\.\d{1,3})?)$/i);
      return match ? Number(match[1]) * 1000000 + Math.round(Number(match[2]) * 1000) : NaN;
    }
    if (!/^(?:\d+(?:\.\d{1,6})?|\.\d{1,6})$/.test(v)) return NaN;
    return Math.round(Number(v) * UNITS[u].factorMm);
  }
  function formatDistance(mm, u) {
    if (u === "station") {
      const [m, dec] = String((mm % 1000000) / 1000).split(".");
      return Math.floor(mm / 1000000) + "+" + m.padStart(3, "0") + (dec ? "." + dec : "");
    }
    return String(Number((mm / UNITS[u].factorMm).toFixed(UNITS[u].dec)));
  }
  function changeUnit() {
    const fields = [...$("chainInputs").querySelectorAll("input")];
    const mm = fields.map((el, i) => readDistance(el.value, i));
    const invalid = fields.findIndex((f, i) => f.value.trim() && (!Number.isSafeInteger(mm[i]) || mm[i] > 1e12));
    if (invalid >= 0) {
      $("chainUnit").value = state.unit;
      $("chainError").textContent = "Correct this value or clear it before switching units.";
      fields[invalid].focus();
      return;
    }
    state.unit = $("chainUnit").value;
    setMethod(state.method);
    mm.forEach((n, i) => { if (Number.isFinite(n)) $("mark" + i).value = formatDistance(n, fieldUnit(i)); });
    readChainage();
  }

  function readChainage(showErrors = false) {
    const fields = [...$("chainInputs").querySelectorAll("input")];
    const whole = fields.map((el, i) => readDistance(el.value, i));
    const isZoneOnly = state.method === "zone_lengths";
    const isMarks = state.method === "marks";
    const sign = isMarks ? Math.sign(whole[1] - whole[0]) : (isZoneOnly ? 1 : Number($("chainSign").value));
    const marks = isZoneOnly ? [0] : [whole[0]];
    let error = "";
    const loopStart = isZoneOnly ? 0 : 1;
    for (let i = loopStart; i < whole.length; i++) {
      const next = isMarks ? whole[i] : marks[marks.length - 1] + sign * whole[i];
      if (next < 0) error = "Chainage must stay at or above zero. Check the start and direction.";
      else if (!error && (next - marks[marks.length - 1]) * sign <= 0) {
        error = isMarks
          ? "Readings are not in one increasing or decreasing order."
          : "Every zone must have a positive length.";
      }
      marks.push(next);
    }
    const incomplete = whole.some(n => !Number.isSafeInteger(n) || n > 1e12);
    const bad = fields.findIndex((el, i) => el.value.trim() && (!Number.isSafeInteger(whole[i]) || whole[i] > 1e12));
    const hint = bad >= 0
      ? (fieldUnit(bad) === "station" ? "Use km + metres, for example 12+345 or 12+345.5." : "Use a positive number or zero (up to 6 decimal places).")
      : (isZoneOnly ? "Fill in all four zone lengths." : "Fill in all five readings.");
    const errEl = $("chainError");
    errEl.textContent = "";
    if (!incomplete && error && isMarks && whole.slice(1).every(n => n > 0)) {
      const savedMm = [...whole];
      errEl.append(document.createTextNode("These readings aren’t in one order. Resetting the tape at the end of each zone? "));
      const switchBtn = document.createElement("button");
      switchBtn.type = "button";
      switchBtn.className = "text-link inline-switch";
      switchBtn.textContent = "Switch to Start + zone lengths";
      switchBtn.onclick = () => {
        setMethod("lengths");
        savedMm.forEach((mm, i) => { $("mark" + i).value = formatDistance(mm, fieldUnit(i)); });
        readChainage(true);
      };
      errEl.append(switchBtn);
    } else if (incomplete) {
      if (showErrors || bad >= 0) errEl.textContent = hint;
    } else if (error) {
      errEl.textContent = error;
    }
    if (incomplete || error) {
      $("chainPreview").innerHTML = "";
      $("unitConvNote").hidden = true;
      return null;
    }
    const result = marks.map(n => n / 1000);
    const showOrig = state.unit !== "m";
    $("chainPreview").innerHTML = zones().map((z, i) => {
      const origMm = Math.abs(marks[i + 1] - marks[i]);
      const u = isZoneOnly ? fieldUnit(i) : fieldUnit(i + 1);
      const sub = showOrig && u !== "m" ? `<small>${formatDistance(origMm, u)} ${UNITS[u].label}</small>` : "";
      return `<div>${zoneName(z)}<strong>${span(result, i)} m</strong>${sub}</div>`;
    }).join("") + `<div>Total<strong>${metres(Math.abs(result[4] - result[0]))} m</strong></div>`;
    $("unitConvNote").hidden = !showOrig;
    return result;
  }

  function setMethod(method, marks) {
    state.method = method;
    const isMarks = method === "marks";
    const isLengths = method === "lengths";
    const isZoneOnly = method === "zone_lengths";
    $("lengthTools").hidden = isMarks;
    $("chainSignWrap").hidden = isZoneOnly;
    const uInfo = UNITS[state.unit] || UNITS.m;
    const hint = state.unit === "station"
      ? (isZoneOnly ? "No start post needed — enter each zone length in metres (starts at 0 m)."
        : isLengths ? "Start as km + m (e.g. 12+345). Enter each zone length in metres."
        : "Use km + metres at each boundary, e.g. 12+345 means 12,345 m.")
      : (isZoneOnly ? `Measure each zone end-to-end (starts at 0) ${uInfo.hint}.`
        : isLengths ? `Enter the start mark and four tape lengths (reset at each zone end) ${uInfo.hint}.`
        : `Enter all five cumulative boundaries in increasing or decreasing order ${uInfo.hint}.`);
    $("chainHelp").textContent = hint;
    document.querySelectorAll("[data-method]").forEach(btn => {
      btn.classList.toggle("active", btn.dataset.method === method);
      btn.setAttribute("aria-pressed", String(btn.dataset.method === method));
    });
    requestAnimationFrame(() => syncPill($("chainMode"), ".seg-btn.active", 0, "chainMode"));
    if (marks && marks.length === 5 && isLengths) $("chainSign").value = marks[4] < marks[0] ? "-1" : "1";
    const labels = isZoneOnly
      ? ["Upstream", "Gateway", "Core", "Exit"]
      : isLengths ? ["Start", "Upstream", "Gateway", "Core", "Exit"]
      : ["Upstream", "Gateway", "Core", "Exit", "Downstream"];
    $("chainInputs").classList.toggle("four-cols", isZoneOnly);
    $("chainInputs").innerHTML = labels.map((label, i) => {
      const u = fieldUnit(i);
      const uLbl = UNITS[u].label;
      let v = "";
      if (marks && marks.length === 5) {
        const mm = isZoneOnly ? Math.round(span(marks, i) * 1000)
          : isLengths && i ? Math.round(span(marks, i - 1) * 1000)
          : Math.round(marks[i] * 1000);
        v = formatDistance(mm, u);
      }
      const padClass = uLbl.length > 2 ? " unit-wide" : "";
      return `<label>${label}<span class="${padClass}"><input type="text" inputmode="${u === "station" ? "text" : "decimal"}" id="mark${i}" maxlength="20" autocomplete="off" required value="${v}" placeholder="${u === "station" ? "km+mmm" : ""}"><i>${uLbl}</i></span></label>`;
    }).join("");
    readChainage();
  }

  function checkCount() {
    const count = [...document.querySelectorAll(".checks input,.checks select")].filter(el => el.value).length;
    $("checkCount").textContent = `${count} / 9`;
  }

  function setupPage(step) {
    if (state.running) return;
    if (state.activeTab) state.returnTab = state.activeTab;
    state.activeTab = null;
    document.body.classList.add("setup-mode");
    $("guideBtn").hidden = step===1;
    $("onboarding").hidden = false;
    $("engineerPage").hidden = step !== 1;
    $("surveyForm").hidden = step !== 2;
    document.querySelectorAll(".steps li").forEach((el,i) => {
      el.removeAttribute("aria-current");
      if (i + 1 === step) el.setAttribute("aria-current", "step");
      el.classList.toggle("done", i + 1 < step);
      el.firstChild.textContent = i + 1 < step ? "✓" : i+1;
    });
    $("engineerLine").textContent = [$("soName").value, $("soDesig").value, $("office").value].join(" · ");
    $("openTimer").firstChild.textContent = state.returnTab ? "Save and return " : "Open stopwatch ";
    $("setupNotice").textContent = state.sessionLogs.length
      ? `${state.sessionLogs.length} local readings saved. Export and clear them in Stopwatch before changing sites. Existing readings keep their original distances.` : "";
    if (step === 2) {
      requestAnimationFrame(() => syncPill($("chainMode"), ".seg-btn.active", 0, "chainMode"));
      autoDetectGpsIfGranted();
    }
    window.scrollTo(0,0);
  }

  function bindSetup() {
    $("guideBtn").onclick = () => $("guide").showModal();
    $("engineerForm").onsubmit = e => { e.preventDefault(); setupPage(2); };
    if ($("btnDemoReviewer")) {
      $("btnDemoReviewer").onclick = () => {
        $("soName").value = "Hackathon Reviewer";
        $("soDesig").value = "Evaluator";
        $("office").value = "Chennai, Tamil Nadu";
        $("toSurvey").disabled = false;
        saveSetup();
        updateHeaderChrome();
        setupPage(2);
        showToast("Reviewer mode active — click the highlighted yellow button to load the studied data.");
      };
    }
    $("editEngineer").onclick = $("surveyBack").onclick = () => setupPage(1);
    $("editSurvey").onclick = () => setupPage(2);
    bindProfile();
    bindPlaces();
    $("chainUnit").onchange = changeUnit;
    $("chainInputs").oninput = () => readChainage();
    $("chainSign").onchange = () => readChainage();
    $("siteChecks").oninput = checkCount;
    $("copyLength").onclick = () => {
      const src = state.method === "zone_lengths" ? 0 : 1;
      const last = state.method === "zone_lengths" ? 3 : 4;
      if (!$("mark" + src).reportValidity() || !(readDistance($("mark" + src).value, src) > 0)) return;
      for (let i = src + 1; i <= last; i++) $("mark" + i).value = $("mark" + src).value;
      readChainage();
    };
    document.querySelectorAll("[data-method]").forEach(b => b.onclick = () => {
      if (b.dataset.method === state.method) return;
      const start = state.method !== "zone_lengths" ? $("mark0").value : "";
      const marks = readChainage();
      setMethod(b.dataset.method, marks);
      if (!marks && b.dataset.method !== "zone_lengths" && start) $("mark0").value = start;
    });
    $("surveyForm").onsubmit = e => {
      e.preventDefault();
      if ($("detectGps").disabled) { gpsRequest++; $("detectGps").disabled=false; $("gpsMessage").textContent=""; }
      roadRequest?.abort();
      const marks = readChainage(true);
      if (!marks) { $("mark0").focus(); return; }
      const s = state.setup;
      if (state.sessionLogs.length && s.stretch_name && (
        s.stretch_name !== $("tStretch").value.trim() || s.road_class !== $("ctxRoadClass").value ||
        (s.location_name && s.location_name !== $("ctxLocation").value.trim()))) {
        $("setupNotice").textContent = "Local readings belong to another site. Restore the saved site to export and clear those readings first.";
        setPin(s.pin || null);
        $("ctxLocation").value = s.location_name || "";
        $("tStretch").value = s.stretch_name;
        $("ctxRoadClass").value = s.road_class;
        return;
      }
      if (state.sessionLogs.length && s.boundaries_m && String(marks) !== String(s.boundaries_m)) {
        if (!confirm("Existing readings retain their recorded chainage. Use these new marks for future readings at the same site?")) return;
      }
      if (s.stretch_name && (s.stretch_name!==$("tStretch").value.trim() || s.location_name!==$("ctxLocation").value.trim()) && state.photos.some(p => !p.isDemo)) {
        if (!confirm("Changing the survey site removes attached real photos. Continue?")) return;
        state.photos = [];
        renderPhotos();
      }
      if (s.stretch_name && s.pin && (s.stretch_name!==$("tStretch").value.trim() || s.location_name!==$("ctxLocation").value.trim())
          && JSON.stringify(pin)===JSON.stringify(s.pin)) setPin(null);
      state.marks = marks;
      $("soVerified").checked = false;
      saveSetup();
      document.body.classList.remove("setup-mode");
      $("onboarding").hidden = true;
      renderStopwatchControls();
      renderLastReading();
      renderSessionLogs();
      switchTab(state.returnTab || "viewStopwatch");
      refreshAll();
    };
  }

  function activePrimaryRows() {
    if (!$("includeSessionLogs").checked) return state.primaryCsvRows;
    if (!state.primaryCsvRows.length) return state.sessionLogs;
    // A re-imported backup must not double the weight of local crossings.
    const key = r => JSON.stringify([r.run_id, r.zone, r.direction, r.timestamp_iso]);
    const local = new Set(state.sessionLogs.filter(r => r.run_id).map(key));
    return [...state.primaryCsvRows.filter(r => !local.has(key(r))), ...state.sessionLogs];

  }
  function activePrimaryLabel() {
    const csvPart = state.primaryCsvName || "";
    const sCount = $("includeSessionLogs").checked ? state.sessionLogs.length : 0;
    if (!csvPart && !sCount) return "No observations";
    if (!csvPart) return `Stopwatch (${sCount})`;
    if (!sCount) return csvPart;
    return `${csvPart} + local (${activePrimaryRows().length} combined)`;
  }

  /* =========================================================================
     Custom Minimal SVG Library
     ========================================================================= */
  function vehicleIconSvg(cls, className = "veh-ico", stroke = "currentColor", fillAccent = "none") {
    if (cls === "Car/SUV") {
      return `<svg class="${className}" viewBox="0 0 56 26" aria-hidden="true">
        <path d="M5 17h46v-4.5c0-1.5-1.2-2.5-2.8-2.8L41 8.5 34.5 3.5H18L11.5 9l-5 1.3C5.6 10.6 5 11.6 5 12.6V17z" fill="${fillAccent}" stroke="${stroke}" stroke-width="1.8" stroke-linejoin="round"/>
        <path d="M18.5 5.5H33l4.6 3.5H14.5z" fill="none" stroke="${stroke}" stroke-width="1.2" opacity="0.7"/>
        <circle cx="15" cy="18.5" r="4.2" fill="#FFFFFF" stroke="${stroke}" stroke-width="1.8"/>
        <circle cx="41" cy="18.5" r="4.2" fill="#FFFFFF" stroke="${stroke}" stroke-width="1.8"/>
      </svg>`;
    }
    if (cls === "2W") {
      return `<svg class="${className}" viewBox="0 0 56 26" aria-hidden="true">
        <circle cx="14" cy="18.5" r="4.5" fill="#FFFFFF" stroke="${stroke}" stroke-width="1.8"/>
        <circle cx="42" cy="18.5" r="4.5" fill="#FFFFFF" stroke="${stroke}" stroke-width="1.8"/>
        <path d="M14 18.5l8-8.5h10l6.5 8.5M23 10l-2-5.5h5M32 10l3.5-5.5h4" fill="none" stroke="${stroke}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
        <circle cx="29" cy="4.2" r="2.2" fill="${stroke}"/>
      </svg>`;
    }
    if (cls === "HGV/Bus") {
      return `<svg class="${className}" viewBox="0 0 56 26" aria-hidden="true">
        <rect x="4" y="4" width="32" height="14" rx="1" fill="${fillAccent}" stroke="${stroke}" stroke-width="1.8"/>
        <path d="M36 9h10.5l4.5 4.8V18H36z" fill="${fillAccent}" stroke="${stroke}" stroke-width="1.8" stroke-linejoin="round"/>
        <path d="M39.5 11.2h5.2l2.8 2.8h-8z" fill="none" stroke="${stroke}" stroke-width="1.1" opacity="0.7"/>
        <circle cx="13" cy="19" r="3.8" fill="#FFFFFF" stroke="${stroke}" stroke-width="1.8"/>
        <circle cx="28" cy="19" r="3.8" fill="#FFFFFF" stroke="${stroke}" stroke-width="1.8"/>
        <circle cx="44" cy="19" r="3.8" fill="#FFFFFF" stroke="${stroke}" stroke-width="1.8"/>
      </svg>`;
    }
    // Agri/3W/Cycle (rural 3-wheeler / utility silhouette)
    return `<svg class="${className}" viewBox="0 0 56 26" aria-hidden="true">
      <circle cx="14" cy="18.8" r="4" fill="#FFFFFF" stroke="${stroke}" stroke-width="1.8"/>
      <circle cx="41" cy="18.8" r="3.8" fill="#FFFFFF" stroke="${stroke}" stroke-width="1.8"/>
      <path d="M10 17V9.5c0-2 1.2-3 3-3h18c3 0 5 1.8 6.2 4.5l4.8 3.2V17H10z" fill="${fillAccent}" stroke="${stroke}" stroke-width="1.8" stroke-linejoin="round"/>
      <line x1="25" y1="6.5" x2="25" y2="17" stroke="${stroke}" stroke-width="1.2" opacity="0.7"/>
      <path d="M32 6.5L36.5 12" stroke="${stroke}" stroke-width="1.2" opacity="0.7"/>
    </svg>`;
  }

  function renderCorridorSchematicSvg(diag) {
    const zones = state.boot.constants.zones;
    const W = 880, H = 332;
    const pl = 52, pr = 32, pt = 28, pb = 136;
    const cw = W - pl - pr, ch = H - pt - pb;
    const bayW = cw / zones.length;
    const xCenter = (zIdx) => pl + bayW * zIdx + bayW / 2;

    const zRows = (diag && diag.has_data && diag.zone_summary) ? diag.zone_summary : [];
    const byZone = Object.fromEntries(zRows.map((r) => [r.zone, r]));
    const maxObserved = zRows.length ? Math.max(...zRows.map((r) => Math.max(r.v85 || 0, r.v_mean || 0, r.v50 || 0))) : 80;
    const yMax = Math.max(80, Math.ceil((maxObserved * 1.18) / 20) * 20);
    const yPos = (v) => pt + ch - (v / yMax) * ch;

    let g = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Longitudinal corridor speed profile schematic">`;
    g += `<rect x="0" y="0" width="${W}" height="${H}" fill="#FFFFFF"/>`;

    // Alternating zone bay tint
    zones.forEach((z, i) => {
      const bx = pl + i * bayW;
      g += `<rect x="${bx}" y="${pt}" width="${bayW}" height="${H - pt - 28}" fill="${i % 2 === 1 ? "#FAF9F6" : "#FFFFFF"}"/>`;
      if (i > 0) g += `<line x1="${bx}" y1="${pt}" x2="${bx}" y2="${H - 28}" stroke="#dfe8f2" stroke-width="1" stroke-dasharray="4 4"/>`;
    });

    // Horizontal speed grid
    for (let yv = 0; yv <= yMax; yv += 20) {
      const yy = yPos(yv);
      g += `<line x1="${pl}" y1="${yy}" x2="${W - pr}" y2="${yy}" stroke="${yv === 0 ? "#102e50" : "#e7eff6"}" stroke-width="${yv === 0 ? 1.2 : 1}"/>`;
      g += `<text x="${pl - 8}" y="${yy + 3.5}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="end" fill="#506580">${yv}</text>`;
    }
    g += `<text x="14" y="${pt + ch / 2}" font-family="Public Sans, sans-serif" font-size="11" fill="#506580" text-anchor="middle" transform="rotate(-90 14 ${pt + ch / 2})">km/h</text>`;

    // Connecting lines between observed zones ONLY
    if (zRows.length > 1) {
      const p85 = zRows.map((r) => `${xCenter(zones.indexOf(r.zone)).toFixed(1)},${yPos(r.v85).toFixed(1)}`).join(" ");
      const p50 = zRows.map((r) => `${xCenter(zones.indexOf(r.zone)).toFixed(1)},${yPos(r.v50).toFixed(1)}`).join(" ");
      g += `<polyline points="${p85}" fill="none" stroke="#102e50" stroke-width="2.2"/>`;
      g += `<polyline points="${p50}" fill="none" stroke="#506580" stroke-width="1.6" stroke-dasharray="5 4"/>`;
    }

    // Lamm |ΔV85| badges between consecutive observed zones
    if (diag && diag.lamm_transitions && diag.lamm_transitions.length) {
      diag.lamm_transitions.forEach((tr) => {
        const i1 = zones.indexOf(tr.from_zone);
        const i2 = zones.indexOf(tr.to_zone);
        const mx = (xCenter(i1) + xCenter(i2)) / 2;
        const my = Math.min(yPos(tr.from_v85), yPos(tr.to_v85)) - 10;
        const col = tr.rating === "Poor" ? "#991B1B" : (tr.rating === "Fair" ? "#7C4A03" : "#0F5132");
        const bg = tr.rating === "Poor" ? "#FEF1F1" : (tr.rating === "Fair" ? "#FEF7E6" : "#ECFDF3");
        const txt = `ΔV85 ${tr.delta_v85 >= 0 ? "+" : ""}${tr.delta_v85.toFixed(1)} (${tr.rating})`;
        const ty = Math.max(pt + 6, my);
        g += `<rect x="${mx - 62}" y="${ty}" width="124" height="17" rx="2" fill="${bg}" stroke="${col}" stroke-width="0.9"/>`;
        g += `<text x="${mx}" y="${ty + 11.5}" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="${col}">${esc(txt)}</text>`;
      });
    }

    // Zone points or honest "No observations" marker
    zones.forEach((z, i) => {
      const cx = xCenter(i);
      const r = byZone[z];
      if (!r) {
        g += `<line x1="${cx}" y1="${yPos(0)}" x2="${cx}" y2="${yPos(yMax * 0.25)}" stroke="#ccd8e5" stroke-width="1" stroke-dasharray="3 3"/>`;
        g += `<text x="${cx}" y="${yPos(yMax * 0.13)}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#596f86">NO DATA</text>`;
        return;
      }
      const y85 = yPos(r.v85), y50 = yPos(r.v50), ym = yPos(r.v_mean);
      // Drop hairline from V85 down to road schematic
      g += `<line x1="${cx}" y1="${y85}" x2="${cx}" y2="${yPos(0)}" stroke="#ccd8e5" stroke-width="1"/>`;
      // Mean diamond (distinct from V50 median!)
      g += `<polygon points="${cx},${ym - 4.8} ${cx + 4.8},${ym} ${cx},${ym + 4.8} ${cx - 4.8},${ym}" fill="#1D3557" stroke="#FFFFFF" stroke-width="0.8"/>`;
      // V50 median hollow circle
      g += `<circle cx="${cx}" cy="${y50}" r="4.2" fill="#FFFFFF" stroke="#102e50" stroke-width="1.8"/>`;
      // V85 solid safety-orange circle
      g += `<circle cx="${cx}" cy="${y85}" r="5.2" fill="#C8430D" stroke="#FFFFFF" stroke-width="1.2"/>`;
      // Crisp value readout above V85; keep median label strictly above 0 km/h axis
      const lblY = Math.max(pt + 12, y85 - 10);
      const medY = (y50 + 13 > yPos(0) - 4) ? Math.max(pt + 22, lblY - 12) : (y50 + 13);
      if (Math.abs(r.v85 - r.v50) < 0.15) {
        g += `<text x="${cx}" y="${lblY}" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="#102e50">V85/med ${r.v85.toFixed(1)}</text>`;
      } else {
        g += `<text x="${cx}" y="${lblY}" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="#102e50">${r.v85.toFixed(1)}</text>`;
        g += `<text x="${cx}" y="${medY}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#506580">med ${r.v50.toFixed(1)}</text>`;
      }
    });

    // Lower Architectural Road Plan Strip
    const ry = 228, rh = 44;
    g += `<line x1="${pl}" y1="${ry - 14}" x2="${W - pr}" y2="${ry - 14}" stroke="#ccd8e5" stroke-width="1"/>`;
    // Settlement Core buildings flanking road
    const coreX = pl + 2 * bayW;
    [[14, 14, 18, 9], [42, 12, 24, 11], [78, 13, 20, 10], [122, 12, 28, 11], [160, 14, 22, 9]].forEach(([dx, dy, bw, bh]) => {
      g += `<rect x="${coreX + dx}" y="${ry - dy}" width="${bw}" height="${bh}" fill="#dfe8f2" stroke="#596f86" stroke-width="0.9"/>`;
    });
    [[20, rh + 3, 24, 9], [58, rh + 3, 20, 9], [130, rh + 3, 28, 9]].forEach(([dx, dy, bw, bh]) => {
      g += `<rect x="${coreX + dx}" y="${ry + dy}" width="${bw}" height="${bh}" fill="#dfe8f2" stroke="#596f86" stroke-width="0.9"/>`;
    });

    // Road carriageway ribbon
    g += `<rect x="${pl}" y="${ry}" width="${cw}" height="${rh}" fill="#e7eff6" stroke="#102e50" stroke-width="1.4"/>`;
    g += `<line x1="${pl + 6}" y1="${ry + rh / 2}" x2="${W - pr - 6}" y2="${ry + rh / 2}" stroke="#FFFFFF" stroke-width="1.6" stroke-dasharray="10 7"/>`;

    // Approach direction arrow in Upstream
    g += `<path d="M${pl + 24} ${ry + rh / 2} h42 m-8 -5 l8 5 l-8 5" fill="none" stroke="#102e50" stroke-width="1.6"/>`;

    // Gateway transverse markings & posts
    const gwX = pl + bayW;
    [34, 48, 60, 70, 78].forEach((off) => {
      g += `<line x1="${gwX + off}" y1="${ry + 3}" x2="${gwX + off}" y2="${ry + rh - 3}" stroke="#C8430D" stroke-width="1.8"/>`;
    });
    g += `<circle cx="${gwX + 102}" cy="${ry - 5}" r="3.2" fill="#C8430D"/>`;
    g += `<circle cx="${gwX + 102}" cy="${ry + rh + 5}" r="3.2" fill="#C8430D"/>`;

    // Settlement Core pedestrian zebra crossing
    const zX = coreX + bayW / 2 - 12;
    [5, 13, 21, 29, 37].forEach((dy) => {
      g += `<rect x="${zX}" y="${ry + dy}" width="24" height="4" fill="#FFFFFF" stroke="#506580" stroke-width="0.5"/>`;
    });

    // Exit arrow
    const exX = pl + 3 * bayW;
    g += `<path d="M${exX + bayW - 68} ${ry + rh / 2} h42 m-8 -5 l8 5 l-8 5" fill="none" stroke="#102e50" stroke-width="1.6"/>`;

    // Zone labels & sample counts
    zones.forEach((z, i) => {
      const cx = xCenter(i);
      const r = byZone[z];
      const nTxt = r ? `n = ${r.n}${r.n < 30 ? " (<30)" : ""}` : "n = 0";
      const nCol = r ? (r.n < 30 ? "#7C4A03" : "#0F5132") : "#596f86";
      g += `<text x="${cx}" y="${ry + rh + 24}" font-family="ui-sans-serif,system-ui,sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="#102e50">${esc(z.toUpperCase())}</text>`;
      g += `<text x="${cx}" y="${ry + rh + 39}" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="${nCol}">${esc(nTxt)}</text>`;
    });

    g += `</svg>`;
    return g;
  }

  // Honest Wilkinson dot-plot distribution (every dot = 1 real OBSERVED reading!)
  function renderDistributionSvg(diag) {
    const rows = diag.filtered_df || [];
    if (!rows.length) return "";
    const speeds = rows.map((r) => Number(r.speed_kmh)).filter((v) => Number.isFinite(v));
    if (!speeds.length) return "";

    const binW = 5;
    const minB = Math.max(0, Math.floor((Math.min(...speeds) - 5) / binW) * binW);
    const maxB = Math.ceil((Math.max(...speeds, minB + 40) + 5) / binW) * binW;
    const bins = new Map();
    speeds.forEach((s) => {
      const b = Math.floor(s / binW) * binW;
      bins.set(b, (bins.get(b) || 0) + 1);
    });
    const maxStack = Math.max(1, ...bins.values());

    const W = 780, H = 204, pl = 42, pr = 26, pt = 44, pb = 48;
    const cw = W - pl - pr, ch = H - pt - pb;
    const xPos = (v) => pl + ((v - minB) / Math.max(binW, maxB - minB)) * cw;
    const dotR = clamp((cw / ((maxB - minB) / binW)) * 0.34, 3.2, 6.2);
    const stepY = Math.min(dotR * 2.25, ch / Math.max(1, maxStack));

    let g = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Distribution of observed vehicle speeds">`;
    g += `<rect x="0" y="0" width="${W}" height="${H}" fill="#FFFFFF"/>`;
    g += `<line x1="${pl}" y1="${pt + ch}" x2="${W - pr}" y2="${pt + ch}" stroke="#102e50" stroke-width="1.2"/>`;

    const tickStep = (maxB - minB) > 90 ? 20 : 10;
    for (let v = minB; v <= maxB; v += tickStep) {
      const x = xPos(v);
      g += `<line x1="${x}" y1="${pt + ch}" x2="${x}" y2="${pt + ch + 5}" stroke="#102e50" stroke-width="1"/>`;
      g += `<text x="${x}" y="${pt + ch + 18}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#506580">${v}</text>`;
    }

    // Stacked dots
    bins.forEach((cnt, b) => {
      const cx = xPos(b + binW / 2);
      for (let i = 0; i < cnt; i++) {
        const cy = pt + ch - dotR - 2 - i * stepY;
        g += `<circle cx="${cx}" cy="${cy}" r="${dotR}" fill="#e7eff6" stroke="#102e50" stroke-width="1.1"/>`;
      }
    });

    // Reference lines: V50 (median), Mean (V_mean), V85 — staggered across 3 lanes to prevent overlap
    if (speeds.length >= 2) {
      const markers = [
        { label: `V50 ${diag.overall_v50.toFixed(1)}`, v: diag.overall_v50, color: "#102e50", dash: "4 3" },
        { label: `Mean ${diag.overall_vmean.toFixed(1)}`, v: diag.overall_vmean, color: "#1D3557", dash: "2 2" },
        { label: `V85 ${diag.overall_v85.toFixed(1)}`, v: diag.overall_v85, color: "#C8430D", dash: "" },
      ].sort((a, b) => a.v - b.v);

      const laneRight = [-999, -999, -999];
      markers.forEach((m) => {
        const mx = xPos(m.v);
        const tx = clamp(mx, pl + 38, W - pr - 38);
        let lane = 0;
        for (let l = 0; l < 3; l++) {
          if (tx - 44 > laneRight[l]) { lane = l; break; }
          lane = l;
        }
        laneRight[lane] = tx + 44;
        const ly = 12 + lane * 13;
        g += `<line x1="${mx}" y1="${ly + 3}" x2="${mx}" y2="${pt + ch}" stroke="${m.color}" stroke-width="1.5"${m.dash ? ` stroke-dasharray="${m.dash}"` : ""}/>`;
        g += `<text x="${tx}" y="${ly}" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="${m.color}">${esc(m.label)}</text>`;
      });
    } else {
      const mx = xPos(speeds[0]);
      g += `<line x1="${mx}" y1="24" x2="${mx}" y2="${pt + ch}" stroke="#C8430D" stroke-width="1.4" stroke-dasharray="3 2"/>`;
      g += `<text x="${clamp(mx, pl + 52, W - pr - 52)}" y="16" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="#C8430D">n=1: ${speeds[0].toFixed(1)} km/h</text>`;
    }

    g += `<text x="${pl + cw / 2}" y="${H - 8}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#506580">Speed (km/h) · 1 dot = 1 real observation</text>`;
    return g + `</svg>`;
  }

  function renderGatewayDecaySvg(gw) {
    if (!gw || !gw.available) {
      return `<div class="note note-info">Log observations in both <strong>Gateway</strong> and <strong>Settlement Core</strong> to measure mid-village speed rebound.</div>`;
    }
    const maxV = Math.max(80, gw.gateway_v85, gw.core_v85) * 1.15;
    const W = 420, H = 96, pl = 86, barW = 286;
    const wGw = (gw.gateway_v85 / maxV) * barW;
    const wCo = (gw.core_v85 / maxV) * barW;
    const colCo = gw.rebound_flag ? "#991B1B" : "#0F5132";
    return `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Gateway vs Settlement Core V85 comparison">
      <text x="0" y="29" font-family="Public Sans, sans-serif" font-size="11" font-weight="600" fill="#506580">Gateway V85</text>
      <rect x="${pl}" y="16" width="${barW}" height="18" fill="#e7eff6"/>
      <rect x="${pl}" y="16" width="${wGw}" height="18" fill="#102e50"/>
      <text x="${pl + Math.min(wGw + 6, barW - 36)}" y="29" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" fill="${wGw > barW - 46 ? "#FFFFFF" : "#102e50"}">${gw.gateway_v85.toFixed(1)}</text>
      <text x="0" y="61" font-family="Public Sans, sans-serif" font-size="11" font-weight="600" fill="#506580">Core V85</text>
      <rect x="${pl}" y="48" width="${barW}" height="18" fill="#e7eff6"/>
      <rect x="${pl}" y="48" width="${wCo}" height="18" fill="${colCo}"/>
      <text x="${pl + Math.min(wCo + 6, barW - 36)}" y="61" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" fill="${wCo > barW - 46 ? "#FFFFFF" : colCo}">${gw.core_v85.toFixed(1)}</text>
      <text x="${pl}" y="86" font-family="Public Sans, sans-serif" font-size="11" fill="#506580">Rebound threshold: +10.0 km/h (Core − Gateway)</text>
    </svg>`;
  }

  function renderLammSvg(transitions) {
    if (!transitions || !transitions.length) {
      return `<div class="note note-info">Log observations in at least <strong>2 corridor zones</strong> to evaluate Lamm transition consistency (|&Delta;V85|).</div>`;
    }
    const maxD = Math.max(30, ...transitions.map((t) => t.abs_delta_v85)) * 1.15;
    const rowH = 30, pl = 132, barW = 240, W = 420, H = 26 + transitions.length * rowH + 18;
    const xPos = (v) => pl + (v / maxD) * barW;
    let g = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Lamm speed consistency delta V85 bars">`;
    [10, 20].forEach((thr) => {
      const tx = xPos(thr);
      g += `<line x1="${tx}" y1="10" x2="${tx}" y2="${H - 22}" stroke="${thr === 10 ? "#0F5132" : "#991B1B"}" stroke-width="1" stroke-dasharray="3 3"/>`;
      g += `<text x="${tx}" y="${H - 8}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#506580">${thr}</text>`;
    });
    transitions.forEach((t, i) => {
      const y = 16 + i * rowH;
      const bw = Math.max(2, (t.abs_delta_v85 / maxD) * barW);
      const col = t.rating === "Poor" ? "#991B1B" : (t.rating === "Fair" ? "#B45309" : "#0F5132");
      g += `<text x="0" y="${y + 13}" font-family="Public Sans, sans-serif" font-size="11" fill="#102e50">${esc(t.from_zone.replace("Settlement Core", "Core"))}→${esc(t.to_zone.replace("Settlement Core", "Core"))}</text>`;
      g += `<rect x="${pl}" y="${y}" width="${barW}" height="17" fill="#e7eff6"/>`;
      g += `<rect x="${pl}" y="${y}" width="${bw}" height="17" fill="${col}"/>`;
      g += `<text x="${pl + barW + 6}" y="${y + 12}" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" fill="${col}">${t.abs_delta_v85.toFixed(1)}</text>`;
    });
    g += `</svg>`;
    return g;
  }

  function renderClassGapSvg(filteredRows) {
    const classes = state.boot.constants.vehicle_classes;
    const stats = [];
    let maxS = 80;
    classes.forEach((cls) => {
      const vals = filteredRows.filter((r) => r.vehicle_class === cls).map((r) => Number(r.speed_kmh)).filter((v) => Number.isFinite(v)).sort((a, b) => a - b);
      if (vals.length) {
        const pct = (p) => {
          const idx = (p / 100) * (vals.length - 1);
          const lo = Math.floor(idx), hi = Math.ceil(idx);
          return vals[lo] + (vals[hi] - vals[lo]) * (idx - lo);
        };
        const row = { cls, n: vals.length, min: vals[0], v50: pct(50), v85: pct(85), max: vals[vals.length - 1] };
        maxS = Math.max(maxS, row.max);
        stats.push(row);
      } else {
        stats.push({ cls, n: 0 });
      }
    });
    maxS = Math.ceil((maxS * 1.1) / 20) * 20;
    const pl = 92, barW = 286, W = 420, rowH = 27, H = 18 + classes.length * rowH + 22;
    const xPos = (v) => pl + (v / maxS) * barW;

    let g = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Observed speed ranges by vehicle class">`;
    for (let v = 0; v <= maxS; v += 20) {
      const x = xPos(v);
      g += `<line x1="${x}" y1="8" x2="${x}" y2="${H - 22}" stroke="#e7eff6" stroke-width="1"/>`;
      g += `<text x="${x}" y="${H - 8}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#506580">${v}</text>`;
    }
    stats.forEach((s, i) => {
      const cy = 22 + i * rowH;
      g += `<text x="0" y="${cy + 3.5}" font-family="Public Sans, sans-serif" font-size="11" font-weight="600" fill="#102e50">${esc(CLASS_SHORT[s.cls] || s.cls)}</text>`;
      if (!s.n) {
        g += `<text x="${pl + 4}" y="${cy + 3.5}" font-family="Public Sans, sans-serif" font-size="11" fill="#596f86">n = 0 (not logged)</text>`;
        return;
      }
      g += `<line x1="${xPos(s.min)}" y1="${cy}" x2="${xPos(s.max)}" y2="${cy}" stroke="#102e50" stroke-width="2"/>`;
      g += `<circle cx="${xPos(s.v50)}" cy="${cy}" r="4" fill="#FFFFFF" stroke="#102e50" stroke-width="1.6"/>`;
      g += `<circle cx="${xPos(s.v85)}" cy="${cy}" r="4.5" fill="#C8430D"/>`;
      g += `<text x="${pl + barW + 6}" y="${cy + 3.5}" font-family="Public Sans, sans-serif" font-size="11" fill="#506580">n=${s.n}</text>`;
    });
    g += `</svg>`;
    return g;
  }

  function renderUncertaintySvg(filteredRows, weatherSplit) {
    const bands = [
      { key: "≤ 5%", count: 0, col: "#0F5132" },
      { key: "5–10%", count: 0, col: "#1D3557" },
      { key: "10–20%", count: 0, col: "#B45309" },
      { key: "> 20%", count: 0, col: "#C8430D" },
      { key: "Unbnd", count: 0, col: "#991B1B" },
    ];
    filteredRows.forEach((r) => {
      const e = numOrNull(r.error_pct);
      if (e === null) bands[4].count++;
      else if (e <= 5) bands[0].count++;
      else if (e <= 10) bands[1].count++;
      else if (e <= 20) bands[2].count++;
      else bands[3].count++;
    });
    const maxC = Math.max(1, ...bands.map((b) => b.count));
    const W = 420, H = 96, pl = 52, barW = 326;
    let g = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Timing uncertainty distribution">`;
    bands.forEach((b, i) => {
      const y = 8 + i * 17;
      const bw = b.count ? Math.max(3, (b.count / maxC) * barW) : 0;
      g += `<text x="0" y="${y + 10.5}" font-family="Public Sans, sans-serif" font-size="11" fill="#506580">${b.key}</text>`;
      g += `<rect x="${pl}" y="${y}" width="${barW}" height="12" fill="#e7eff6"/>`;
      if (bw) g += `<rect x="${pl}" y="${y}" width="${bw}" height="12" fill="${b.col}"/>`;
      g += `<text x="${pl + barW + 6}" y="${y + 10}" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" fill="#102e50">${b.count}</text>`;
    });
    g += `</svg>`;

    const total = Math.max(1, filteredRows.length);
    const wEntries = Object.entries(weatherSplit || {});
    const segs = wEntries.map(([k, v]) => `<div style="width:${((v / total) * 100).toFixed(1)}%;background:${WEATHER_COLORS[k] || "#506580"};height:100%;" title="${esc(k)}: ${v}"></div>`).join("");
    const legend = wEntries.map(([k, v]) => `<span class="lg-item"><span class="lg-dot" style="background:${WEATHER_COLORS[k] || "#506580"}"></span>${esc(k)} (${v})</span>`).join("");
    return g + `<div style="display:flex;height:7px;background:#e7eff6;margin-top:0.5rem;border:1px solid #ccd8e5;">${segs}</div><div class="chart-legend" style="margin-top:0.35rem;">${legend}</div>`;
  }

  // Conceptual placement by zone
  function renderTreatmentStripSvg(screened) {
    const zones = state.boot.constants.zones;
    const stMap = Object.fromEntries(screened.map((r) => [r.treatment_id, r.status]));
    const byZ = {};
    if (state.lastDiag && state.lastDiag.has_data) {
      state.lastDiag.zone_summary.forEach((r) => { byZ[r.zone] = r; });
    }
    const W = 920, H = 98, bw = W / 4;
    let g = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Corridor zone treatment placement map">`;
    zones.forEach((z, i) => {
      const x = i * bw;
      g += `<rect x="${x}" y="0" width="${bw}" height="${H}" fill="${i % 2 === 1 ? "#FAF9F6" : "#FFFFFF"}" stroke="#ccd8e5" stroke-width="1"/>`;
      g += `<text x="${x + 12}" y="20" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" fill="#102e50">${esc(z.toUpperCase())}${i < 3 ? " →" : ""}</text>`;
      const obsTxt = byZ[z] ? `V85 ${byZ[z].v85.toFixed(1)} · n=${byZ[z].n}` : "No observed speeds";
      g += `<text x="${x + 12}" y="36" font-family="Public Sans, sans-serif" font-size="11" fill="#506580">${esc(obsTxt)}</text>`;

      let cx = x + 11;
      (ZONE_TX_MAP[z] || []).forEach((tid) => {
        const st = stMap[tid];
        const col = st === "RED CARD" ? "#991B1B" : (st === "CONDITIONAL" ? "#7C4A03" : "#0F5132");
        const bg = st === "RED CARD" ? "#FEF1F1" : (st === "CONDITIONAL" ? "#FEF7E6" : "#ECFDF3");
        g += `<rect x="${cx}" y="52" width="31" height="22" rx="2" fill="${bg}" stroke="${col}" stroke-width="1"/>`;
        g += `<text x="${cx + 15.5}" y="67" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="${col}"${st === "RED CARD" ? ' text-decoration="line-through"' : ""}>${tid}</text>`;
        cx += 34;
      });
    });
    g += `</svg>`;
    return g;
  }

  function renderWhoSvg(curve, refs, obsMarkers) {
    const W = 780, H = 290, pl = 52, pr = 26, pt = 22, pb = 54;
    const cw = W - pl - pr, ch = H - pt - pb;
    const xPos = (v) => pl + ((v - 10) / 100) * cw;
    const yPos = (p) => pt + ch - (p / 100) * ch;
    let g = `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Rosén and Sander pedestrian fatality curve">`;
    g += `<rect x="0" y="0" width="${W}" height="${H}" fill="#FFFFFF"/>`;
    for (let pv = 0; pv <= 100; pv += 20) {
      const yy = yPos(pv);
      g += `<line x1="${pl}" y1="${yy}" x2="${W - pr}" y2="${yy}" stroke="#e7eff6" stroke-width="1"/>`;
      g += `<text x="${pl - 8}" y="${yy + 3.5}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="end" fill="#506580">${pv}%</text>`;
    }
    for (let vv = 10; vv <= 110; vv += 20) {
      const xx = xPos(vv);
      g += `<line x1="${xx}" y1="${pt}" x2="${xx}" y2="${H - pb}" stroke="#F3F2EE" stroke-width="1"/>`;
      g += `<text x="${xx}" y="${H - pb + 16}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#506580">${vv}</text>`;
    }
    g += `<line x1="${pl}" y1="${pt}" x2="${pl}" y2="${H - pb}" stroke="#102e50" stroke-width="1.2"/>`;
    g += `<line x1="${pl}" y1="${H - pb}" x2="${W - pr}" y2="${H - pb}" stroke="#102e50" stroke-width="1.2"/>`;
    g += `<text x="${pl + cw / 2}" y="${H - 18}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#506580">Impact speed (km/h)</text>`;
    g += `<text x="14" y="${pt + ch / 2}" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#506580" transform="rotate(-90 14 ${pt + ch / 2})">Fatality risk (%)</text>`;

    const pts = curve.map((d) => `${xPos(d.v).toFixed(1)},${yPos(d.p_pct).toFixed(1)}`).join(" ");
    g += `<polyline points="${pts}" fill="none" stroke="#102e50" stroke-width="2.2"/>`;

    const placed = [];
    const overlaps = (bx, by, bw, bh) => placed.some((p) => !(bx + bw + 4 < p.x || bx > p.x + p.w + 4 || by + bh + 4 < p.y || by > p.y + p.h + 4));
    const placeBox = (ax, ay, bw, bh, cands) => {
      for (const [dx, dy] of cands) {
        const bx = clamp(ax + dx, pl + 4, W - pr - bw - 2);
        const by = clamp(ay + dy, pt + 2, H - pb - bh - 4);
        if (!overlaps(bx, by, bw, bh)) {
          placed.push({ x: bx, y: by, w: bw, h: bh });
          return [bx, by];
        }
      }
      const bx = clamp(ax + cands[0][0], pl + 4, W - pr - bw - 2);
      const by = clamp(pt + 2 + placed.length * (bh + 5), pt + 2, H - pb - bh - 4);
      placed.push({ x: bx, y: by, w: bw, h: bh });
      return [bx, by];
    };

    const refCands = {
      30: [[10, -40], [10, -68], [-104, -40]],
      50: [[-106, -42], [12, -38], [-106, -72]],
    };
    refs.forEach((rf) => {
      const col = rf.v === 30 ? "#0F5132" : "#7C4A03";
      const xx = xPos(rf.v), yy = yPos(rf.p_pct);
      const bw = 96, bh = 17;
      const [tx, ty] = placeBox(xx, yy, bw, bh, refCands[rf.v] || [[10, -34], [-106, -34]]);
      g += `<line x1="${xx}" y1="${yy}" x2="${tx + bw / 2}" y2="${ty + bh / 2}" stroke="${col}" stroke-width="1"/>`;
      g += `<polygon points="${xx},${yy - 4.5} ${xx + 4.5},${yy} ${xx},${yy + 4.5} ${xx - 4.5},${yy}" fill="${col}"/>`;
      g += `<rect x="${tx}" y="${ty}" width="${bw}" height="${bh}" rx="2" fill="#FFFFFF" stroke="${col}" stroke-width="0.9"/>`;
      g += `<text x="${tx + bw / 2}" y="${ty + 11.5}" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="${col}">${rf.v} km/h: ${rf.p_pct.toFixed(1)}%</text>`;
    });

    obsMarkers.forEach((m) => {
      const xx = xPos(clamp(m.v85, 10, 110)), yy = yPos(m.p_pct);
      const bw = 114, bh = 17;
      const [tx, ty] = placeBox(xx, yy, bw, bh, [[14, -64], [14, -92], [-126, -64], [-126, -36], [14, -26], [14, 14]]);
      g += `<line x1="${xx}" y1="${yy}" x2="${tx + bw / 2}" y2="${ty + bh / 2}" stroke="#C8430D" stroke-width="1"/>`;
      g += `<circle cx="${xx}" cy="${yy}" r="4.8" fill="#C8430D" stroke="#FFFFFF" stroke-width="1"/>`;
      g += `<rect x="${tx}" y="${ty}" width="${bw}" height="${bh}" rx="2" fill="#FDF1EC" stroke="#C8430D" stroke-width="0.9"/>`;
      g += `<text x="${tx + bw / 2}" y="${ty + 11.5}" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="#C8430D">${esc(m.zone)}: ${m.v85.toFixed(1)}</text>`;
    });
    return g + `</svg>`;
  }

  function renderNilssonBarSvg(n) {
    const low = (n.ratio_n_3_6 - 1) * 100;
    const mid = n.change_pct_elvik_4_1;
    const high = (n.ratio_n_4_5 - 1) * 100;
    const lo = Math.min(low, high, 0) - 5;
    const hi = Math.max(low, high, 0) + 5;
    const span = Math.max(10, hi - lo);
    const W = 680, H = 74, pl = 26, pr = 26, cw = W - pl - pr;
    const xPos = (v) => pl + ((v - lo) / span) * cw;
    const x0 = xPos(0), xMin = xPos(Math.min(low, high)), xMax = xPos(Math.max(low, high)), xMid = xPos(mid);
    const fmtPct = (v) => Math.abs(v) >= 10000 ? `${v >= 0 ? "+" : "-"}${Math.abs(v).toExponential(1)}%` : `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;
    return `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Nilsson power model fatality change range">
      <line x1="${pl}" y1="36" x2="${W - pr}" y2="36" stroke="#ccd8e5" stroke-width="2"/>
      <line x1="${x0}" y1="22" x2="${x0}" y2="50" stroke="#102e50" stroke-width="1.4" stroke-dasharray="3 2"/>
      <text x="${clamp(x0, pl + 16, W - pr - 16)}" y="15" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#506580">0%</text>
      <rect x="${xMin}" y="30" width="${Math.max(4, xMax - xMin)}" height="12" fill="#FDF1EC" stroke="#C8430D" stroke-width="1.5"/>
      <circle cx="${xMid}" cy="36" r="5.5" fill="#C8430D"/>
      <text x="${clamp(xMin, pl + 38, W - pr - 38)}" y="60" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#102e50">${fmtPct(Math.min(low, high))}</text>
      <text x="${clamp(xMax, pl + 38, W - pr - 38)}" y="60" font-family="Public Sans, sans-serif" font-size="11" text-anchor="middle" fill="#102e50">${fmtPct(Math.max(low, high))}</text>
      <text x="${clamp(xMid, pl + 64, W - pr - 64)}" y="15" font-family="Public Sans, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="#C8430D">n=4.1: ${fmtPct(mid)}</text>
    </svg>`;
  }

  /* =========================================================================
     Stopwatch Controls & View Updates
     ========================================================================= */
  const classLabel = { "Car/SUV":"Car / SUV", "2W":"Two-wheeler", "HGV/Bus":"Truck / Bus", "Agri/3W/Cycle":"Agri / 3W / Cycle" };
  const SW_REQUIRED = [
    ["swZone", "survey zone"],
    ["swDirection", "direction"],
    ["swWeather", "weather & light"],
    ["swVantage", "observer position"],
  ];
  const missingStopwatchFields = () => SW_REQUIRED.filter(([id]) => !$(id).value).map(([id, label]) => ({ id, label }));
  const selectedRoute = () => !$("swZone").value ? [] : ($("swZone").value === "All zones" ? route() : [$("swZone").value]);
  const currentZone = () => state.run?.zones[state.run.splits.length] || selectedRoute()[0] || null;
  const activeTrapLen = () => { const z = currentZone(); return z ? segment(z).length : 0; };

  function renderStopwatchControls() {
    const run = state.run;
    const missing = run ? [] : missingStopwatchFields();
    const ready = !missing.length;
    const current = currentZone();
    const segInfo = current ? segment(current) : null;
    const next = run?.zones[run.splits.length + 1];
    const ordered = $("swDirection").value === "Departure" ? [...zones()].reverse() : zones();
    const video = $("swVantage").value === "Fixed Video Timestamp";
    $("liveTiming").hidden = video;
    $("videoInputDetails").hidden = !video;
    $("captureControls").disabled = $("extraMethods").disabled = !!run;
    $("captureControls").classList.toggle("needs-setup", !ready);
    $("capturePrompt").hidden = ready || !!run;
    for (const [id] of SW_REQUIRED) {
      const miss = !$(id).value;
      $(id).dataset.missing = String(miss);
      $(id).closest("label")?.classList.toggle("is-missing", miss);
    }
    document.querySelectorAll("[data-tab],#editSurvey,#btnOpenSetup").forEach(b => b.disabled = !!run);
    $("swVehicleGrid").innerHTML = state.boot.constants.vehicle_classes.map(vc =>
      `<button type="button" class="veh-btn" aria-pressed="${vc === state.vehicleClass}" data-vclass="${vc}">${vehicleIconSvg(vc)}<span>${classLabel[vc]}</span></button>`
    ).join("");
    $("deckContextHint").textContent = segInfo ? `${zoneName(current)} · ${segInfo.length} m` : "Select zone";
    $("deckContextHint").classList.toggle("wide", $("deckContextHint").textContent.length > 17);
    $("chronoDeck").classList.toggle("is-running", !!run);
    $("chronoDeck").classList.toggle("is-waiting", !ready && !run);
    const sequence = run?.zones || selectedRoute();
    $("zoneStep").textContent = !ready
      ? "Setup needed"
      : (sequence.length === 1 ? "Single zone" : `Zone ${sequence.indexOf(current) + 1} / ${sequence.length}`);
    $("totalTime").textContent = "Total 00.00 s";
    $("chronoStateLabel").textContent = run ? "Timing" : (ready ? "Ready" : "Setup needed");
    $("runCue").textContent = run
      ? `${next ? "Change zone" : "Finish"} at ${segInfo.to} m`
      : ready
        ? `Start at ${segInfo.from} m · ${zoneName(current)}`
        : `Select: ${missing.map(m => m.label).join(", ")}`;
    $("btnStartStop").hidden = !!next;
    $("btnNextZone").hidden = !next;
    $("btnAbortRun").hidden = !run;
    $("btnStartStop").innerHTML = run
      ? '<b class="stop-icon"></b> Finish &amp; save'
      : ready
        ? '<b class="play-icon"></b> Start timing'
        : 'Choose settings above';
    if (next) $("btnNextZone").textContent = `Next zone → ${zoneName(next)}`;
    $("totalLength").textContent = `${metres(Math.abs(state.marks[4] - state.marks[0]))} m total`;
    $("runRoute").innerHTML = ordered.map((z, i) => {
      const seg = segment(z);
      const split = run?.splits.find(r => r.zone === z);
      const n = state.sessionLogs.filter(r => r.zone === z).length;
      const isCur = Boolean(current) && z === current;
      return `<div class="route-stop ${split ? "complete" : isCur ? "current" : ""}">
        <span>${split ? "✓" : i + 1}</span><div><strong>${zoneName(z)}</strong><small>${seg.from} → ${seg.to} m</small></div>
        <div><strong>${seg.length} m</strong><small>${split ? split.delta_t_s.toFixed(3) + " s" : n + " logged"}</small></div>
      </div>`;
    }).join("");
    $("routeHint").textContent = !sequence.length
      ? "Choose Survey zone and Direction above to preview your timing route."
      : sequence.length === 4
        ? "Follow one vehicle. Tap at each boundary, then finish to save all four readings."
        : "Time one vehicle between the two marks of the selected zone.";
    updateHeaderChrome();
    updateVideoPreview();
  }

  function updateHeaderChrome() {
    const name = $("soName").value.trim();
    $("initials").textContent = name.split(/\s+/).slice(0,2).map(w => w[0]).join("").toUpperCase();
    $("setupChipText").textContent = name;
    const n = state.sessionLogs.length;
    $("includeSessionLbl").textContent = `Include local readings (${n})`;
    $("recentLogsSummary").textContent = `Recent observations (${n})`;
    $("obsCountVal").textContent = String(n);
    $("btnUndoLast").disabled = state.running || !n;
    $("sessionLogArea").querySelectorAll(".delete-row").forEach(btn => btn.disabled=state.running);
    $("btnDownloadSessionCsv").disabled = !n;
    $("btnDownloadActiveCsv").disabled = !activePrimaryRows().length;
    $("btnClearSession").disabled = !n;
  }

  function renderLastReading() {
    const r = state.lastReading;
    const alertEl = $("lastReadingAlert");
    if (!r) {
      $("lastSpeedVal").innerHTML = `— <span class="unit">km/h</span>`;
      $("lastSpeedSub").textContent = "No completed readings yet.";
      alertEl.innerHTML = "";
      return;
    }
    $("lastSpeedVal").innerHTML = `${Number(r.speed_kmh).toFixed(1)} <span class="unit">km/h</span>`;
    const hiTxt = r.v_high_kmh !== null ? `${Number(r.v_high_kmh).toFixed(1)}` : "∞";
    const errTxt = r.error_pct !== null ? `±${Number(r.error_pct).toFixed(1)}%` : "unbounded";
    $("lastSpeedSub").textContent = `${r.record_id} · ${r.vehicle_class} · ${r.zone} · ${Number(r.delta_t_s).toFixed(3)} s · [${Number(r.v_low_kmh).toFixed(1)}–${hiTxt}] (${errTxt})`;

    const notes = [];
    if (r.trap_length_m < 50 && r.speed_kmh > 70) {
      notes.push(`<div class="note note-warn">Speed ${r.speed_kmh.toFixed(1)} km/h on a ${r.trap_length_m} m trap — widen trap to 50 m+ to reduce ±0.2 s timing error.</div>`);
    }
    if (r.error_pct === null) {
      notes.push(`<div class="note note-err">Elapsed time (${Number(r.delta_t_s).toFixed(3)} s) is ≤ 0.2 s reaction bound. Tap Undo last if accidental.</div>`);
    }
    if (r.speed_kmh > 180 || r.speed_kmh < 2) {
      notes.push(`<div class="note note-warn">Speed outside [2, 180] km/h — retained for audit review. Undo last if mis-tapped.</div>`);
    }
    if (["Night/Glare", "Rain/Wet", "Fog"].includes(r.light_weather)) {
      notes.push(`<div class="note note-info">${esc(r.light_weather)}: actual human timing error may exceed ±0.2 s.</div>`);
    }
    alertEl.innerHTML = notes.join("");
  }

  function renderSessionLogs() {
    const logs = state.sessionLogs;
    if (!logs.length) {
      $("sessionLogArea").innerHTML = '<p class="caption">Your completed timings will appear here.</p>';
      return;
    }
    const body = [...logs].reverse().map((r,i) => `<tr>
      <td><button class="delete-row" type="button" data-index="${logs.length-i-1}" aria-label="Delete ${esc(r.record_id)}" title="Delete reading">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 6h18M9 6V3h6v3m-9 0 1 15h10l1-15M10 10v7m4-7v7"/></svg></button></td>
      <td><strong>${zoneName(r.zone)}</strong><small>${esc(r.record_id)}</small></td>
      <td><strong>${Number(r.speed_kmh).toFixed(1)}</strong></td>
      <td>${esc(r.vehicle_class)}<small>${esc(r.run_id || "—")}</small></td>
      <td>${esc(r.direction)}</td>
      <td>${esc(r.trap_length_m)} m<small>${esc(r.chainage_or_gps)}</small></td>
      <td>${Number(r.delta_t_s).toFixed(3)} s</td>
      <td>${r.error_pct != null ? "±"+Number(r.error_pct).toFixed(1)+"%" : "∞"}</td>
      <td>${esc(r.light_weather)}</td><td>${esc(r.vantage)}</td>
      <td>${esc(r.video_or_photo_ref || "—")}</td>
    </tr>`).join("");
    $("sessionLogArea").innerHTML = `<div class="tbl-scroll"><table class="spec dense">
      <thead><tr><th></th><th>Zone</th><th>km/h</th><th>Vehicle / run</th><th>Direction</th><th>Distance</th><th>Time</th><th>Error</th><th>Weather</th><th>Position</th><th>Video</th></tr></thead>
      <tbody>${body}</tbody></table></div>`;
  }

  function makeReading(seconds, runId, video = false, notes = "") {
    const {zone,from,to,length} = segment(currentZone());
    const calc = computeTrapSpeedLocal(length, seconds);
    return {
      run_id: runId, timestamp_iso: new Date().toISOString(),
      stretch_name: $("tStretch").value.trim(), road_class: $("ctxRoadClass").value,
      chainage_or_gps: `${from} to ${to} m`, zone, direction: $("swDirection").value,
      vehicle_class: state.vehicleClass, trap_length_m: length, delta_t_s: seconds,
      speed_kmh: calc.speed_kmh, v_low_kmh: calc.v_low_kmh, v_high_kmh: calc.v_high_kmh,
      error_pct: calc.error_pct, light_weather: $("swWeather").value,
      vantage: video ? "Fixed Video Timestamp" : $("swVantage").value,
      video_or_photo_ref: video ? $("swMediaRef").value.trim() : "",
      notes, provenance: "OBSERVED",
    };
  }

  function applyLogs(message) {
    state.lastReading = state.sessionLogs.at(-1);
    saveJson(SESSION_KEY, state.sessionLogs);
    drawTime(0);
    renderStopwatchControls();
    renderLastReading();
    renderSessionLogs();
    showToast(message);
    refreshAll();
  }

  function commitRun(rows) {
    for (const row of rows) {
      row.record_id = nextRecordId();
      state.sessionLogs.push(row);
    }
    const extra = $("includeSessionLogs").checked ? "" : " Local readings are excluded from analysis.";
    applyLogs(`Saved ${rows.length} reading${rows.length > 1 ? "s" : ""} · ${rows[0].run_id}${extra}`);
  }

  function deleteReading(index) {
    const r = state.sessionLogs[index];
    if (state.running || !r) return;
    if (!confirm(`Delete ${r.record_id} · ${r.zone} · ${r.speed_kmh} km/h? Other readings for this vehicle will stay.`)) return;
    state.sessionLogs.splice(index,1);
    applyLogs(`Deleted ${r.record_id}`);
  }

  function drawTime(t) {
    const [sec,part] = t.toFixed(2).padStart(5,"0").split(".");
    $("secInt").textContent = sec;
    $("secPart").textContent = "."+part;
    const total = t + (state.run?.splits.reduce((a,r)=>a+r.delta_t_s,0) || 0);
    $("totalTime").textContent = "Total "+total.toFixed(2).padStart(5,"0")+" s";
    $("chronoDigits").classList.toggle("long-time", sec.length>2);
    $("chronoDigits").classList.toggle("extended-time", sec.length>3);
    $("sweep").setAttribute("stroke-dasharray", `${t % 60} 60`);
    $("fractionRing").setAttribute("stroke-dasharray", `${t % 1} 1`);
    $("hand").setAttribute("transform", `rotate(${t * 6} 200 200)`);
  }

  function tickChrono() {
    if (!state.run) return;
    drawTime((performance.now() - state.run.start)/1000);
    state.rafId = requestAnimationFrame(tickChrono);
  }

  const runId = () => "R-" + crypto.getRandomValues(new Uint32Array(1))[0].toString(16).toUpperCase().padStart(8,"0");

  function finishRun(save) {
    const rows = state.run.splits;
    state.running = false;
    state.run = null;
    cancelAnimationFrame(state.rafId);
    if (save) commitRun(rows);
    else {
      drawTime(0);
      renderStopwatchControls();
      showToast("Run cancelled. No readings saved.", "undo");
    }
  }

  function markBoundary() {
    if ($("liveTiming").hidden) return;
    if (!state.running) {
      const missing = missingStopwatchFields();
      if (missing.length) {
        const first = $(missing[0].id);
        $("captureControls").scrollIntoView({ behavior: "smooth", block: "center" });
        first.focus({ preventScroll: true });
        $("captureControls").classList.remove("flash-missing");
        void $("captureControls").offsetWidth;
        $("captureControls").classList.add("flash-missing");
        showToast(`Select ${missing.map(m => m.label).join(", ")} first.`);
        return;
      }
      const now = performance.now();
      state.running = true;
      state.run = {id:runId(), start:now, zones:selectedRoute(), splits:[]};
      $("swToast").classList.add("hidden");
      renderStopwatchControls();
      tickChrono();
      return;
    }
    const now = performance.now();
    const run = state.run;
    const ms = Math.round(now - run.start);
    if (ms <= 0) return;
    run.splits.push(makeReading(ms/1000,run.id));
    run.start = now;
    if (run.splits.length === run.zones.length) finishRun(true);
    else {
      drawTime(0);
      renderStopwatchControls();
    }
  }

  function bindTimer() {
    $("bezel").innerHTML = Array.from({length:12},(_,i)=>{
      const r = Math.PI*i/6;
      const major = i % 3 === 0;
      return `<text x="${200+142*Math.sin(r)}" y="${200-142*Math.cos(r)+4.5}" fill="${major ? "#0f172a" : "#64748b"}" text-anchor="middle" font-size="${major ? "13.5" : "11"}" font-weight="${major ? "700" : "550"}">${String(i*5).padStart(2,"0")}</text>`;
    }).join("");
    $("ticks").innerHTML = Array.from({length:60},(_,i) => {
      const five = i % 5 === 0, quart = i % 15 === 0;
      const stroke = quart ? "#0c3560" : (five ? "#334155" : "#cbd5e1");
      return `<path d="M200 22v${quart ? 16 : (five ? 12 : 7)}" stroke="${stroke}" stroke-width="${quart ? 2.4 : (five ? 1.8 : 1.1)}" transform="rotate(${i*6} 200 200)"/>`;
    }).join("");
    $("swVehicleGrid").onclick = e => {
      const b = e.target.closest("[data-vclass]");
      if (!b || state.running) return;
      state.vehicleClass = b.dataset.vclass;
      renderStopwatchControls();
    };
    for (const id of ["swZone","swWeather","swDirection","swVantage"]) {
      $(id).onchange = () => {
        state.swExplicit = true;
        if (!missingStopwatchFields().length && $("swToast").textContent.startsWith("Select ")) {
          $("swToast").classList.add("hidden");
        }
        saveSetup();
        renderStopwatchControls();
      };
    }
    $("btnStartStop").onclick = $("btnNextZone").onclick = markBoundary;
    $("btnAbortRun").onclick = () => finishRun(false);
    $("btnUndoLast").onclick = () => deleteReading(state.sessionLogs.length - 1);
    $("sessionLogArea").onclick = e => {
      const b = e.target.closest("[data-index]");
      if (b) deleteReading(Number(b.dataset.index));
    };
    document.addEventListener("keydown", e => {
      if ($("liveTiming").hidden || state.activeTab !== "viewStopwatch" || e.code !== "Space" || e.altKey || e.ctrlKey || e.metaKey) return;
      if (e.target !== document.body && !e.target.matches("#btnStartStop,#btnNextZone")) return;
      e.preventDefault();
      if (!e.repeat) markBoundary();
    });
    window.addEventListener("beforeunload", e => {
      if (state.running) { e.preventDefault(); e.returnValue = true; }
    });
  }

  function updateVideoPreview() {
    const a = parseTimestampSec($("vidMarkA").value);
    const b = parseTimestampSec($("vidMarkB").value);
    const hasMarks = Boolean($("vidMarkA").value.trim() || $("vidMarkB").value.trim());
    $("vidDeltaT").readOnly = hasMarks;
    if (hasMarks) $("vidDeltaT").value = a != null && b != null && b > a ? (b-a).toFixed(3) : "";
    const dt = numOrNull($("vidDeltaT").value);
    $("btnLogVideo").disabled = true;
    const missing = missingStopwatchFields();
    if (missing.length) {
      $("vidPreview").textContent = `Select ${missing.map(m => m.label).join(", ")} above before saving a video reading.`;
      return;
    }
    if (selectedRoute().length !== 1 || !dt || dt <= 0 || !$("vidDeltaT").validity.valid) {
      $("vidPreview").textContent = selectedRoute().length > 1 ? "Choose a single survey zone above to save a video reading."
        : hasMarks ? "Enter both timestamps in order, as seconds or mm:ss.ss." : "Enter positive elapsed seconds to preview speed.";
      return;
    }
    try {
      const calc = computeTrapSpeedLocal(activeTrapLen(), dt);
      const hi = calc.v_high_kmh !== null ? `${calc.v_high_kmh.toFixed(1)} km/h` : "unbounded";
      const er = calc.error_pct !== null ? `±${calc.error_pct.toFixed(1)}%` : "∞";
      let html = `<div class="note ${calc.trap_warning || calc.outlier_flag ? "note-warn" : "note-ok"}">
        <span class="mono"><strong>${calc.speed_kmh.toFixed(1)} km/h</strong> (${activeTrapLen()} m / ${dt.toFixed(3)} s) · range ${calc.v_low_kmh.toFixed(1)}–${hi} (${er})</span>
        ${calc.trap_warning ? `<br>${esc(calc.trap_warning)}` : ""}
      </div>`;
      $("vidPreview").innerHTML = html;
      $("btnLogVideo").disabled = false;
    } catch (e) {
      $("vidPreview").innerHTML = `<div class="note note-err">${esc(e.message)}</div>`;
      $("btnLogVideo").disabled = true;
    }
  }

  function renderCsvReport() {
    const parts = [];
    if (state.primaryErrors.length) {
      parts.push(`<div class="note note-err"><strong>${state.primaryErrors.length} invalid row(s) rejected:</strong><br>${state.primaryErrors.slice(0, 20).map(esc).join("<br>")}</div>`);
    }
    if (state.primaryWarnings.length) {
      parts.push(`<div class="note note-warn"><strong>${state.primaryWarnings.length} audit warning(s):</strong><br>${state.primaryWarnings.slice(0, 15).map(esc).join("<br>")}</div>`);
    }
    parts.push(`<p class="caption">Primary spreadsheet rows loaded: <strong>${state.primaryCsvRows.length}</strong>${state.primaryCsvName ? ` (${esc(state.primaryCsvName)})` : ""} · Flagged for review: ${state.primaryFlagged}</p>`);
    const overlap = state.sessionLogs.length + state.primaryCsvRows.length - activePrimaryRows().length;
    if ($("includeSessionLogs").checked && overlap > 0) {
      parts.push(`<p class="caption">${overlap} matching local readings counted only once.</p>`);
    }
    if (state.compErrors.length) parts.push(`<div class="note note-err">Comparison file: ${state.compErrors.slice(0,10).map(esc).join("<br>")}</div>`);
    $("csvReportBody").innerHTML = parts.join("");
    $("compCsvStatus").textContent = state.compName ? `${state.compName} (${state.compRows.length} rows)` : "None loaded";
  }

  /* =========================================================================
     Corridor Visual Engineering Analysis
     ========================================================================= */
  function renderCorridorFilters() {
    const dirs = ["All", ...state.boot.constants.directions];
    const classes = ["All", ...state.boot.constants.vehicle_classes];
    $("corrDirFilter").innerHTML = dirs.map((d) => `<button type="button" class="seg-btn${d === state.corrDir ? " active" : ""}" data-dir="${esc(d)}">${esc(d)}</button>`).join("");
    $("corrClassFilter").innerHTML = classes.map((c) => `<button type="button" class="seg-btn${c === state.corrClass ? " active" : ""}" data-cls="${esc(c)}">${esc(c === "All" ? "All" : (CLASS_SHORT[c] || c))}</button>`).join("");
    $("corrDirFilter").querySelectorAll("button").forEach((b) => {
      b.addEventListener("click", () => { state.corrDir = b.dataset.dir; state.focusZone = null; refreshDiagnostics().catch(e => showBanner(e.message)); });
    });
    $("corrClassFilter").querySelectorAll("button").forEach((b) => {
      b.addEventListener("click", () => { state.corrClass = b.dataset.cls; state.focusZone = null; refreshDiagnostics().catch(e => showBanner(e.message)); });
    });
    requestAnimationFrame(() => {
      syncPill($("corrDirFilter"), ".seg-btn.active", 0, "corrDirFilter");
      syncPill($("corrClassFilter"), ".seg-btn.active", 0, "corrClassFilter");
    });
  }

  function renderExplorer(diag) {
    const host = $("explorer");
    const ordered = state.corrDir === "Departure" ? [...zones()].reverse() : zones();
    const summaries = new Map((diag?.zone_summary || []).map(r => [r.zone,r]));
    const samples = diag?.filtered_df || [];
    const metric = state.corrMetric || "v85";
    const defs = {
      v85: "85% of recorded speeds fall at or below this speed.",
      v_mean: "Mean speed is the sum of the speeds divided by the number of readings.",
      v50: "The median is the middle speed when readings are sorted.",
    };
    const max = Math.max(1,...[...summaries.values()].map(r => r[metric]));
    const selected = state.focusZone || ordered.find(z => summaries.has(z)) || ordered[0];
    const summary = summaries.get(selected);
    const local = samples.filter(r => r.zone === selected);
    const i = zones().indexOf(selected);
    const runs = new Map();
    for (const row of samples) {
      if (!row.run_id) continue;
      if (!runs.has(row.run_id)) runs.set(row.run_id, []);
      runs.get(row.run_id).push(row);
    }
    const linked = [...runs.values()].reverse().filter(rows => rows.length > 1);
    const selectedRun = linked.find(rows => rows[0].run_id === state.focusRun) || linked[0];
    const delta = summaries.get("Gateway") && summaries.get("Settlement Core")
      ? summaries.get("Settlement Core")[metric] - summaries.get("Gateway")[metric] : null;
    host.innerHTML = `<div class="survey-head"><h2>Speed by zone</h2>
      <div class="seg-row">${[["v85","V85"],["v_mean","Mean"],["v50","Median"]].map(([k,label]) =>
        `<button class="seg-btn ${metric === k ? "active" : ""}" aria-pressed="${metric === k}" data-metric="${k}">${label}</button>`).join("")}</div></div>
      <p class="caption">${defs[metric]} All speeds in km/h.</p>
      <div class="profile"><div class="profile-bars">
        ${ordered.map(z => {
          const r = summaries.get(z);
          return `<button data-focus="${z}" aria-pressed="${selected === z}">
            <strong>${zoneName(z)}</strong><span>${r ? `<i style="width:${r[metric]/max*100}%"></i>` : ""}</span>
            <b>${r ? r[metric].toFixed(1) : "—"}</b><small>${r?.n || 0} logged</small></button>`;
        }).join("")}</div>
        <section class="zone-readout">
          <h3>${selected}</h3>
          <small>Survey marks · ${state.marks[i]} to ${state.marks[i+1]} m</small>
          ${summary ? `<div class="zone-stats">
            <div>Minimum<strong>${summary.v_min.toFixed(1)}</strong></div>
            <div>Mean<strong>${summary.v_mean.toFixed(1)}</strong></div>
            <div>Maximum<strong>${summary.v_max.toFixed(1)}</strong></div>
          </div>
          <p>${local.filter(r => r.direction === "Approach").length} approach · ${local.filter(r => r.direction === "Departure").length} departure</p>
          <p>${summary.n < 30 ? `Small sample. ${30-summary.n} more readings to reach 30 for this zone.` : "At least 30 readings in this zone."}</p>`
          : '<p>No matching measurements for this zone.</p>'}
          <button class="text-link" id="timeZone">Time ${zoneName(selected)} →</button>
        </section>
      </div>
      <p class="corr-note">${delta == null ? "Record Gateway and Core to compare their speeds." :
        delta === 0 ? "Core and Gateway have the same speed." : `Core is ${Math.abs(delta).toFixed(1)} km/h ${delta < 0 ? "slower than" : "faster than"} Gateway.`}
      ${diag ? ` Based on ${samples.length} zone readings. A single vehicle can contribute several readings.` : ""}</p>
      ${selectedRun ? `<div class="linked-run"><div class="survey-head"><h3>Follow a vehicle</h3>
        <select aria-label="Select a vehicle run" id="runPicker">${linked.map(([r]) =>
          `<option value="${esc(r.run_id)}" ${r.run_id === selectedRun[0].run_id ? "selected" : ""}>${esc(r.run_id)} · ${esc(r.vehicle_class)} · ${esc(r.direction)}</option>`).join("")}</select></div>
        <div class="run-series">${(selectedRun[0].direction === "Departure" ? [...zones()].reverse() : zones()).map(z => {
          const r = selectedRun.find(row => row.zone === z);
          return `<div>${zoneName(z)}<strong>${r ? r.speed_kmh.toFixed(1)+" km/h" : "—"}</strong><small>${r ? r.trap_length_m+" m · "+r.delta_t_s.toFixed(3)+" s" : "No reading"}</small></div>`;
        }).join("")}</div></div>` : ""}
      ${local.length ? `<details class="drawer-panel"><summary>${zoneName(selected)} readings (${local.length})</summary>
        <div class="tbl-scroll"><table class="spec"><thead><tr><th>Reading</th><th>Run</th><th>Class</th><th>Direction</th><th>Distance</th><th>Seconds</th><th>km/h</th></tr></thead>
        <tbody>${local.map(r => `<tr><td>${esc(r.record_id)}</td><td>${esc(r.run_id || "—")}</td><td>${esc(r.vehicle_class)}</td><td>${esc(r.direction)}</td><td>${r.trap_length_m} m</td><td>${r.delta_t_s}</td><td>${r.speed_kmh}</td></tr>`).join("")}</tbody></table></div></details>` : ""}`;
    host.querySelectorAll("[data-focus]").forEach(b => b.onclick = () => { state.focusZone=b.dataset.focus; renderExplorer(diag); });
    host.querySelectorAll("[data-metric]").forEach(b => b.onclick = () => { state.corrMetric=b.dataset.metric; renderExplorer(diag); });
    requestAnimationFrame(() => {
      const mRow = host.querySelector(".seg-row");
      if (mRow) syncPill(mRow, ".seg-btn.active", 0, "explorerMetric");
    });
    if ($("runPicker")) $("runPicker").onchange = e => { state.focusRun=e.target.value; renderExplorer(diag); };
    $("timeZone").onclick = () => {
      state.swExplicit = true;
      $("swZone").value = selected;
      if (state.corrDir !== "All") $("swDirection").value = state.corrDir;
      if (state.corrClass !== "All") state.vehicleClass = state.corrClass;
      saveSetup();
      renderStopwatchControls();
      switchTab("viewStopwatch");
    };
  }

  async function refreshDiagnostics(reload = false) {
    const seq = ++state.diagSeq;
    const rows = activePrimaryRows();
    $("corridorFilterBar").hidden = !rows.length;
    renderCorridorFilters();
    if (!rows.length) {
      state.lastDiag = null;
      $("corridorContent").innerHTML = `<div class="note" style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px;">
        <span><strong>No observations loaded yet.</strong> Load the real Kolkata GNSS dataset (<a href="https://doi.org/10.5281/zenodo.11235335" target="_blank" rel="noopener">Zenodo 11235335</a> · <a href="https://github.com/aceacedey/Kolkata_Data_PMC_paper_TrafficCountEstimationUsingCrowdSourcedTrajectory" target="_blank" rel="noopener">GitHub source</a>, 299 rows, CC BY 4.0) to inspect live corridor analytics.</span>
        <button type="button" class="btn btn-primary" id="btnLoadKolkataCorr">Load Kolkata dataset (299 rows)</button>
      </div><div class="explorer" id="explorer"></div>`;
      if ($("btnLoadKolkataCorr")) $("btnLoadKolkataCorr").onclick = () => loadKolkataSample({ autoAdvance: false });
      renderExplorer(null);
      return;
    }
    if (reload || !state.lastDiag) {
      const resp = await apiJson("/api/diagnostics",{rows});
      if (seq !== state.diagSeq) return;
      state.lastDiag = resp.diagnostics;
      renderReportSummary();
    }
    let d = state.lastDiag;
    if (state.corrDir !== "All" || state.corrClass !== "All") {
      const resp = await apiJson("/api/diagnostics", {
        rows, direction_filter:state.corrDir, class_filter:state.corrClass === "All" ? null : [state.corrClass],
      });
      if (seq !== state.diagSeq) return;
      d = resp.diagnostics;
    }

    if (!d.has_data) {
      $("corridorContent").innerHTML = `<div class="note note-warn">No observations match direction <strong>${esc(state.corrDir)}</strong> and class <strong>${esc(state.corrClass)}</strong>.</div>`;
      return;
    }

    const unboundedCount = (d.filtered_df || []).filter((r) => numOrNull(r.error_pct) === null).length;
    const errMain = d.mean_err_pct !== null ? `±${d.mean_err_pct.toFixed(1)}%` : "Unbounded";
    const errSub = unboundedCount ? `${unboundedCount} row(s) unbounded (Δt ≤ 0.2 s)` : "Mean ±0.2 s reaction bound";

    const warnHtml = d.honesty_warnings.length
      ? `<div class="warn-stack">${d.honesty_warnings.map((w) => `<div class="note note-warn">${esc(w)}</div>`).join("")}</div>`
      : "";

    const zTableRows = d.zone_summary.map((r) => `<tr>
      <td>${esc(r.zone)}</td>
      <td class="mono">${r.n}</td>
      <td class="mono">${r.v50.toFixed(1)}</td>
      <td class="mono">${r.v_mean.toFixed(1)}</td>
      <td class="mono"><strong>${r.v85.toFixed(1)}</strong></td>
      <td class="mono">${r.v_min.toFixed(1)}–${r.v_max.toFixed(1)}</td>
      <td class="mono">${r.night_pct.toFixed(1)}%</td>
      <td class="mono">${r.wet_pct.toFixed(1)}%</td>
      <td class="mono">${r.mean_err_pct !== null ? `±${r.mean_err_pct.toFixed(1)}%` : "∞"}</td>
    </tr>`).join("");

    $("corridorContent").innerHTML = `
      <div class="explorer" id="explorer"></div>
      <details class="drawer-panel"><summary>Sample limits and warnings (${d.honesty_warnings.length})</summary><div class="drawer-body">${warnHtml || "No active warnings."}</div></details>
      <details class="drawer-panel"><summary>All matching readings · speed profile and distribution</summary><div class="drawer-body">
      <div class="datum-strip">
        <div class="datum-cell">
          <div class="datum-lbl">Sample size (n)</div>
          <div class="datum-val ${d.overall_n < 30 ? "tone-cond" : "tone-ok"}">${d.overall_n}</div>
          <div class="datum-sub">${d.overall_n < 30 ? "Target ≥ 30 per zone" : "Meets n ≥ 30 total"}</div>
        </div>
        <div class="datum-cell">
          <div class="datum-lbl">V85 (85th percentile)</div>
          <div class="datum-val tone-accent">${d.overall_v85.toFixed(1)} <span style="font-size:0.65em;color:#506580;">km/h</span></div>
          <div class="datum-sub">Operating-speed design datum</div>
        </div>
        <div class="datum-cell">
          <div class="datum-lbl">V50 (Median speed)</div>
          <div class="datum-val">${d.overall_v50.toFixed(1)} <span style="font-size:0.65em;color:#506580;">km/h</span></div>
          <div class="datum-sub">Middle reading (50th pct)</div>
        </div>
        <div class="datum-cell">
          <div class="datum-lbl">Mean speed (V<sub>mean</sub>)</div>
          <div class="datum-val" style="color:#1D3557;">${d.overall_vmean.toFixed(1)} <span style="font-size:0.65em;color:#506580;">km/h</span></div>
          <div class="datum-sub">Arithmetic avg · Nilsson basis</div>
        </div>
      </div>


      <div class="chart-box">
        <div class="chart-head">
          <span class="chart-title">Longitudinal Speed Profile &amp; Road Schematic</span>
          <div class="chart-legend">
            <span class="lg-item"><span class="lg-dot" style="background:#C8430D"></span>V85</span>
            <span class="lg-item"><span class="lg-dot" style="background:#FFFFFF;border:1.8px solid #102e50"></span>V50 (Median)</span>
            <span class="lg-item"><span class="lg-dot" style="background:#1D3557;border-radius:0;transform:rotate(45deg);width:7px;height:7px;"></span>Mean (V<sub>mean</sub>)</span>
          </div>
        </div>
        ${renderCorridorSchematicSvg(d)}
      </div>

      <div class="chart-box">
        <div class="chart-head">
          <span class="chart-title">Observed speed distribution <button class="info-dot" type="button" data-glossary aria-label="Explain V50, mean and V85">i</button></span>
          <span class="caption" style="margin:0;">Every dot represents one actual measurement (5 km/h bins)</span>
        </div>
        ${renderDistributionSvg(d)}
      </div>

      </div></details>
      <details class="drawer-panel"><summary>Engineering checks · transitions, vehicle classes and timing error</summary><div class="drawer-body">
      <div class="diag-grid">
        <article class="diag-panel">
          <div class="diag-head"><h3>Gateway Decay</h3><span class="tag t-der">CORE &minus; GW</span></div>
          <div class="diag-finding ${d.gateway_decay.rebound_flag ? "tone-veto" : ""}">${esc(d.gateway_decay.status_message)}</div>
          ${renderGatewayDecaySvg(d.gateway_decay)}
        </article>
        <article class="diag-panel">
          <div class="diag-head"><h3>Transition Consistency</h3><span class="tag t-src">LAMM (1999)</span></div>
          <div class="diag-finding">${d.lamm_transitions.length ? `${d.lamm_transitions.length} consecutive observed pair(s)` : "Requires ≥ 2 observed zones"}</div>
          ${renderLammSvg(d.lamm_transitions)}
          <p class="caption" style="margin-bottom:0;">&le;10 Good &middot; 10–20 Fair &middot; &gt;20 km/h Poor (adapted from tangent-to-curve Criterion II).</p>
        </article>
        <article class="diag-panel">
          <div class="diag-head"><h3>Vehicle-Class Differences</h3><span class="tag t-der">CAR V85 &minus; 2W/AGRI V50</span></div>
          <div class="diag-finding">${esc(d.inter_class_gap.status_message)}</div>
          ${renderClassGapSvg(d.filtered_df || [])}
          <p class="caption" style="margin-bottom:0;">Line = min–max · Hollow ring = V50 median · Orange dot = V85.</p>
        </article>
        <article class="diag-panel">
          <div class="diag-head"><h3>Measurement Uncertainty</h3><span class="tag t-der">&plusmn;0.2 s BOUND</span></div>
          <div class="diag-finding">${esc(errMain)} <span style="font-weight:400;color:#506580;">(${esc(errSub)})</span></div>
          ${renderUncertaintySvg(d.filtered_df || [], d.weather_split)}
        </article>
      </div>

      </div></details>
      <details class="drawer-panel">
        <summary>Zone summary and audit table (n = ${d.overall_n})</summary>
        <div class="drawer-body">
          <div class="tbl-scroll">
            <table class="spec dense">
              <thead><tr><th>Zone</th><th>n</th><th>V50 (Med)</th><th>Mean</th><th>V85</th><th>Min–Max</th><th>Night %</th><th>Wet %</th><th>&plusmn;Err</th></tr></thead>
              <tbody>${zTableRows}</tbody>
            </table>
          </div>
        </div>
      </details>
      <div class="next-step-bar">
        <p>Next step: review the 9 IRC:99 road treatments screened from these speeds.</p>
        <button type="button" class="btn btn-guide-next is-pulsing" id="corrNextTx">Go to Treatments →</button>
      </div>`;
    if ($("corrScrollCue")) $("corrScrollCue").classList.remove("hidden");
    if ($("corrNextTx")) $("corrNextTx").onclick = () => switchTab("viewTreatments");
    renderExplorer(d);
  }

  /* =========================================================================
     Treatments (IRC:99-2018 Visual Intervention Cards)
     ========================================================================= */
  function renderTreatmentCards() {
    const resp = state.lastScreen;
    if (!resp) return;
    const order = { "RED CARD": 0, "CONDITIONAL": 1, "ELIGIBLE": 2 };
    let items = [...resp.screened].sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9));
    if (state.txFilter !== "All") items = items.filter((r) => r.status === state.txFilter);

    const speedBadge = resp.speed_source_mode === "OBSERVED"
      ? `${statusTag("OBSERVED")} <span class="mono">${esc(resp.zone_used)} V85 = ${resp.approach_v85.toFixed(1)} km/h (n=${resp.sample_n}, approach)</span>`
      : (resp.speed_source_mode === "CONTEXT_ESTIMATE"
        ? `${statusTag("ASSUMPTION")} <span class="mono">Est. approach V85 = ${resp.approach_v85.toFixed(0)} km/h (not observed)</span>`
        : `<span class="tag t-der">NO APPROACH SPEED</span> <span class="caption" style="margin:0;">Record an approach at Upstream or Gateway.</span>`);

    const filters = [
      ["All", `Shortlist (${resp.screened.length})`],
      ["RED CARD", `Vetoed (${resp.counts.red})`],
      ["CONDITIONAL", `Conditional (${resp.counts.conditional})`],
      ["ELIGIBLE", `Eligible (${resp.counts.eligible})`],
    ];

    const txById = Object.fromEntries(state.boot.treatments.map((t) => [t.treatment_id, t]));
    const cardsHtml = items.map((r) => {
      const cls = r.status === "RED CARD" ? "st-veto" : (r.status === "CONDITIONAL" ? "st-cond" : "st-ok");
      const prereqs = r.prerequisite_ids ? r.prerequisite_ids.split(";").filter(Boolean).join(", ") : "None";
      const srcRow = txById[r.treatment_id] || {};
      return `<article class="tx-card ${cls}">
        <button type="button" class="tx-diagram" data-model="${esc(r.treatment_id)}" aria-label="Enlarge ${esc(r.name)}">
          ${treatmentDiagramSvg(r.treatment_id)}
          <span aria-hidden="true">⤢</span>
          <em class="tx-loop-tag" aria-hidden="true">Feature highlight</em>
        </button>
        <div class="tx-body">
          <div class="tx-top">
            <span class="tx-id">${esc(r.treatment_id)} &middot; ${esc(r.category)}</span>
            ${statusTag(r.status)}
          </div>
          <h3 class="tx-name">${esc(r.name)}</h3>
          <p class="tx-reason">${esc(r.safety_reason)}</p>
          <div class="tx-bundle">Requires · ${esc(prereqs)}</div>
        </div>
        <details class="tx-details">
          <summary aria-label="Details for ${esc(r.treatment_id)}: ${esc(r.name)}"><span class="mono">${esc(r.irc_ref.split(";")[0])}</span></summary>
          <div class="tx-details-body">
            <p class="tx-kv"><strong>Rule triggers:</strong> ${esc(r.triggered_rules)}</p>
            <p class="tx-kv"><strong>Site checks:</strong> ${esc(r.env_note)}</p>
            <p class="tx-kv"><strong>Compliant alternative:</strong> ${esc(r.compliant_alternative)}</p>
            <p class="tx-kv"><strong>Source clause:</strong> ${esc(r.clause_note)}</p>
            <p class="tx-kv"><strong>Maintenance:</strong> ${esc(r.maintenance_note)}</p>
            ${srcRow.veto_summary ? `<p class="tx-kv"><strong>Engineering limitation:</strong> ${esc(srcRow.veto_summary)}</p>` : ""}
            <p class="tx-kv"><strong>Reference:</strong> ${esc(r.irc_ref)} &middot; <button type="button" class="text-link js-jump-refs">Open Methodology &amp; Sources</button></p>
          </div>
        </details>
      </article>`;
    }).join("");

    $("treatmentsContent").innerHTML = `
      <div class="screen-summary-bar">
        <div>${speedBadge}</div>
        <button type="button" id="reviewChecks" class="text-link">Site checks (${$("checkCount").textContent}) →</button>
      </div>
      <details class="drawer-panel">
        <summary>Where treatments apply along the corridor</summary>
        <div class="drawer-body"><p class="caption">Conceptual placement only. Crossed-out treatments are vetoed.</p>
        ${renderTreatmentStripSvg(resp.screened)}</div>
      </details>
      <p class="caption">Tap to enlarge a concept. Open Details for rules and alternatives.</p>

      <div class="seg-row seg-wrap" id="txFilterRow">
        ${filters.map(([k, lbl]) => `<button type="button" class="seg-btn${state.txFilter === k ? " active" : ""}" data-txf="${esc(k)}">${esc(lbl)}</button>`).join("")}
      </div>

      <div class="tx-grid">${cardsHtml || '<p class="caption">No treatments have this status.</p>'}</div>
      <div class="next-step-bar">
        <p>Next step: price the recommended treatments in Cost estimate (or switch to Bill of quantities &amp; rates).</p>
        <button type="button" class="btn btn-guide-next is-pulsing" id="txNextCost">Go to Cost →</button>
      </div>`;
    if ($("txNextCost")) $("txNextCost").onclick = () => switchTab("viewCost");

    document.querySelectorAll("[data-model]").forEach(b => b.onclick = () => {
      $("modelName").textContent = txById[b.dataset.model].name;
      $("modelScene").innerHTML = treatmentDiagramSvg(b.dataset.model).replaceAll(b.dataset.model, "zoom"+b.dataset.model);
      const modalSvg = $("modelScene").querySelector("svg");
      const copy = {
        T1:"Approach markings face traffic on each side. MoRTH excludes speed breakers on National Highways.",
        T2:"Striped markers identify the offset islands. Keep left of the centre island. The grey disc faces opposing traffic.",
        T3:"Ramps lead up to a flat pedestrian crossing.",
        T4:"Each set has six equally spaced bars. The number and spacing of sets depend on approach conditions.",
        T5:"A crossing warning faces the approach. The opposite assembly shows its back. Confirm the hazard on site.",
        T6:"Road studs mark the edges and centre. The pole carries a solar panel and warning lights.",
        T7:"A set of six raised strips spans the carriageway and paved shoulders. Confirm the location with the road authority.",
        T8:"A level cut-through provides a waiting space between the two lanes. Each approach has a keep-left sign.",
        T9:"Lighting covers the junction. The edge marking stops at the side road."
      };
      $("modelFeature").textContent=copy[b.dataset.model];
      const guide = {
        T1:["035.2015",84,"IRC:35 · Fig. 11.1"], T2:["099.2018",35,"IRC:99 · Fig. 3.8"],
        T3:["099.2018",17,"IRC:99 · Fig. 2.5"], T4:["035.2015",85,"IRC:35 · Fig. 11.2"],
        T5:["067.2012",46,"IRC:67 · Warning signs"], T6:["035.2015",41,"IRC:35 · Road studs"],
        T7:["099.2018",18,"IRC:99 · Fig. 2.6"], T8:["067.2012",45,"IRC:67 · Keep left"]
      }[b.dataset.model];
      $("modelRef").textContent=guide ? guide[2]+" ↗" : "MoRTH portal (4-lane manual) ↗";
      $("modelRef").href=guide ? `https://law.resource.org/pub/in/bis/irc/irc.gov.in.${guide[0]}.pdf#page=${guide[1]}` : "https://morth.gov.in/";
      // Cycle: auto-loop -> highlight locked -> full scene locked
      let mode = 0; // 0 = auto-loop, 1 = highlight, 2 = full scene
      const applyMode = () => {
        if (!modalSvg) return;
        modalSvg.classList.toggle("loop-feature", mode === 0);
        modalSvg.classList.toggle("show-feature", mode === 1);
        const focus = $("modelFocus");
        focus.setAttribute("aria-pressed", String(mode !== 2));
        focus.textContent = mode === 0 ? "Auto-loop: ON" : (mode === 1 ? "Highlight feature" : "Full scene");
      };
      applyMode();
      $("modelFocus").onclick = () => { mode = (mode + 1) % 3; applyMode(); };
      $("modelDialog").showModal();
    });
    $("reviewChecks").onclick = () => {
      setupPage(2);
      $("siteChecks").open = true;
      $("siteChecks").scrollIntoView({block:"center"});
    };
    $("txFilterRow").querySelectorAll("button").forEach((b) => {
      b.addEventListener("click", () => { state.txFilter = b.dataset.txf; renderTreatmentCards(); });
    });
    requestAnimationFrame(() => syncPill($("txFilterRow"), ".seg-btn.active", 0, "txFilterRow"));
    $("treatmentsContent").querySelectorAll(".js-jump-refs").forEach((btn) => {
      btn.addEventListener("click", () => jumpToMethodology());
    });
  }

  async function refreshScreen() {
    const rows = activePrimaryRows();
    $("preSurveyWrap").classList.toggle("hidden", rows.length > 0);
    $("estV85Wrap").classList.toggle("hidden", !$("confirmEst").checked || rows.length > 0);
    const seq = state.refreshSeq;
    const resp = await apiJson("/api/screen", { rows, context: getContext() });
    if (seq !== state.refreshSeq) return;
    state.lastScreen = resp;
    renderTreatmentCards();
  }

  /* =========================================================================
     Cost Estimation (Simple Treatment Selection + Advanced BoQ / State SoR)
     ========================================================================= */
  function setCostMode(mode) {
    const isSimple = mode === "simple";
    $("costModeSimple").classList.toggle("active", isSimple);
    $("costModeSimple").setAttribute("aria-selected", String(isSimple));
    $("costModeAdvanced").classList.toggle("active", !isSimple);
    $("costModeAdvanced").setAttribute("aria-selected", String(!isSimple));
    $("costSimplePane").hidden = !isSimple;
    $("costAdvancedPane").hidden = isSimple;
  }

  function rateLink(r) {
    if (state.rateFile) return /^https?:\/\//i.test(r.source_url) ? `<a href="${esc(r.source_url)}" target="_blank" rel="noopener">Uploaded source ↗</a>` : "Imported";
    if (r.is_non_dsr) return "Quote";
    const original=state.boot.dsr_base_rates[r.item_code];
    return `<a href="${esc(r.source_url)}" target="_blank" rel="noopener">CPWD p. ${esc(r.pdf_page)} ↗</a><small class="rate-check">${original===r.rate_inr ? "Base matched" : "Rate edited"}</small>`;
  }

  function renderDsrEditorRows() {
    const tbody = $("dsrTbody");
    tbody.innerHTML = state.dsrRows.map((r, i) => {
      const link = rateLink(r);
      const val = (x) => (x === null || x === undefined || Number.isNaN(x)) ? "" : x;
      return `<tr data-idx="${i}">
        <td class="mono">${esc(r.item_code)}</td>
        <td>${esc(r.schedule_doc)}</td>
        <td class="mono">${esc(r.mapped_treatments || "")}</td>
        <td>${esc(r.intervention_label)}</td>
        <td class="mono">${esc(r.unit)}</td>
        <td><input type="number" step="0.01" min="0" data-f="rate_inr" value="${esc(val(r.rate_inr))}" placeholder="Quote" /></td>
        <td><input type="number" step="any" min="0" data-f="qty" value="${esc(val(r.qty ?? 0))}" /></td>
        <td><input type="number" step="0.01" min="0" data-f="annual_om_inr" value="${esc(val(r.annual_om_inr))}" placeholder="TBD" /></td>
        <td><input type="number" step="0.5" min="0.5" max="50" data-f="replacement_years" value="${esc(val(r.replacement_years))}" placeholder="—" /></td>
        <td><input type="number" step="0.01" min="0" data-f="replacement_inr" value="${esc(val(r.replacement_inr))}" placeholder="—" /></td>
        <td class="mono" id="adj_${i}">—</td>
        <td class="mono" id="cap_${i}">—</td>
        <td>${link}</td>
      </tr>`;
    }).join("");
    tbody.querySelectorAll("input").forEach((inp) => {
      inp.addEventListener("input", () => {
        const idx = Number(inp.closest("tr").dataset.idx);
        const f = inp.dataset.f;
        state.dsrRows[idx][f] = f === "qty" ? (numOrNull(inp.value) ?? 0) : numOrNull(inp.value);
        if (f==="rate_inr") inp.closest("tr").lastElementChild.innerHTML=rateLink(state.dsrRows[idx]);
        // Sync matching simple-view qty input
        if (f === "qty") {
          const simpleIn = document.querySelector(`[data-sqty-idx="${idx}"]`);
          if (simpleIn) simpleIn.value = inp.value;
        }
        clearTimeout(state.dsrTimer);
        state.dsrTimer = setTimeout(() => refreshDsrEstimate().catch(err => showBanner(err.message)), 180);
      });
    });
  }

  function renderSorTplRows() {
    const tbody = $("sorTplTbody");
    tbody.innerHTML = state.sorRows.map((r, i) => {
      const val = (x) => (x === null || x === undefined || Number.isNaN(x)) ? "" : x;
      return `<tr data-sidx="${i}">
        <td class="mono">${esc(r.treatment_id)}</td>
        <td>${esc(r.treatment_name)}</td>
        <td class="mono">${esc(r.unit_basis || "")}</td>
        <td><input type="number" min="0" step="1" data-sf="capital_inr" value="${esc(val(r.capital_inr))}" /></td>
        <td><input type="number" min="0" step="1" data-sf="annual_om_inr" value="${esc(val(r.annual_om_inr))}" /></td>
        <td><input type="number" min="0.5" max="50" step="0.5" data-sf="replacement_years" value="${esc(val(r.replacement_years))}" /></td>
        <td><input type="number" min="0" step="1" data-sf="replacement_inr" value="${esc(val(r.replacement_inr))}" /></td>
        <td><input type="text" class="wide-in" data-sf="source_doc" value="${esc(val(r.source_doc))}" /></td>
        <td><input type="text" class="wide-in" data-sf="source_page_or_item" value="${esc(val(r.source_page_or_item))}" /></td>
        <td><input type="text" class="wide-in" data-sf="effective_date" value="${esc(val(r.effective_date))}" /></td>
        <td style="text-align:center;"><input type="checkbox" data-sf="verified_flag"${r.verified_flag ? " checked" : ""} /></td>
      </tr>`;
    }).join("");
    tbody.querySelectorAll("input").forEach((inp) => {
      inp.addEventListener("input", () => {
        const idx = Number(inp.closest("tr").dataset.sidx);
        const f = inp.dataset.sf;
        state.sorRows[idx][f] = inp.type === "checkbox" ? inp.checked : (inp.type === "number" ? numOrNull(inp.value) : inp.value);
        clearTimeout(state.dsrTimer);
        state.dsrTimer = setTimeout(() => refreshDsrEstimate().catch(err => showBanner(err.message)), 220);
      });
    });
  }

  function suggestDsrQty(r, corridorLenM) {
    const code = String(r.item_code || "").trim();
    const L = Math.max(50, Number(corridorLenM) || 200);
    const rules = {
      "16.59.1": { qty: 2, note: "1 mandatory sign per direction" },
      "16.59.2": { qty: 2, note: "1 warning sign per approach" },
      "16.60.1": { qty: 0, note: "enter gantry area if used" },
      "16.61":   { qty: 2, note: "1 per direction — verify vs 16.59.1" },
      "16.62":   { qty: Math.max(12, Math.round(L * 0.15)), note: `~${L} m stretch bar/marking estimate` },
      "16.48.1": { qty: Math.max(12, Math.round(L * 0.15)), note: `alt. to thermoplastic (~${L} m)` },
      "16.50":   { qty: Math.max(10, Math.round(L / 10) * 2), note: "~10 m spacing, both edges" },
      "16.65":   { qty: Math.max(6, Math.round(L / 20) * 2), note: "~20 m spacing, both edges" },
      "16.63":   { qty: Math.max(12, Math.round(L * 0.3)), note: `0.3 m kerb channel × ${L} m` },
      "16.68":   { qty: 18, note: "refuge / pad ~6 m × 3 m" },
      "16.69":   { qty: 2, note: "refuge / raised-table kerb" },
      "16.75":   { qty: 4, note: "~7 m × 4 m × 0.15 m table body" },
      "16.90":   { qty: 6, note: "both crossing ramp edges" },
      "8.21.1":  { qty: Math.max(4, Math.round(L / 30) * 2), note: "~30 m spacing on existing poles" },
      "8.20.1":  { qty: Math.max(4, Math.round(L / 30) * 2), note: "~30 m staggered/pair" },
      "8.20.5":  { qty: Math.max(2, Math.round(L / 50)), note: "junction lighting (~50 m)" },
      "12.3.1":  { qty: Math.max(4, Math.round(L / 30)), note: "~30 m pole spacing" },
      "12.3.2":  { qty: Math.max(2, Math.round(L / 50)), note: "~50 m high pole spacing" },
    };
    return rules[code] || null;
  }

  function renderSimpleCostCards() {
    const scrMap = state.lastScreen ? Object.fromEntries(state.lastScreen.screened.map((r) => [r.treatment_id, r])) : {};
    const boq = state.boqRows.length ? state.boqRows : state.dsrRows;
    const assigned = new Map();
    COST_TX_ORDER.forEach((t) => assigned.set(t, []));

    const marks = state.marks || state.setup?.boundaries_m || [];
    const corridorLenM = marks.length >= 2 ? Math.abs(Number(marks[marks.length - 1]) - Number(marks[0])) : 200;

    boq.forEach((r, idx) => {
      const mapped = String(r.mapped_treatments || "").split(";").map((s) => s.trim()).filter(Boolean);
      const primary = mapped[0] || "";
      if (assigned.has(primary)) {
        assigned.get(primary).push({ r, idx, shared: mapped.slice(1) });
      }
    });

    const buildCard = (tid) => {
      const tx = scrMap[tid] || { treatment_id: tid, name: tid, status: "CONDITIONAL" };
      const entries = assigned.get(tid) || [];
      let txCap = 0;
      let hasActive = false;
      let hasQuoteNeeded = false;
      let hasSuggestions = false;
      const isVetoed = tx.status === "RED CARD";

      entries.forEach(({ r }) => {
        const q = Number(r.qty) || 0;
        if (q > 0) {
          hasActive = true;
          if (r.capital_total_inr === null || r.capital_total_inr === undefined) hasQuoteNeeded = true;
          else txCap += Number(r.capital_total_inr);
        }
        const sg = suggestDsrQty(r, corridorLenM);
        if (sg && sg.qty > 0) hasSuggestions = true;
      });
      const subTxt = !hasActive
        ? "₹0"
        : (hasQuoteNeeded ? `${fmtInr(txCap)} + Quote TBD` : fmtInr(txCap));

      const linesHtml = entries.map(({ r, idx, shared }) => {
        const isQuote = r.is_non_dsr || r.item_code === "NON_DSR_MARKET_RATE";
        const rateTxt = (r.adjusted_rate_inr !== null && r.adjusted_rate_inr !== undefined)
          ? `₹${fmtInd(r.adjusted_rate_inr, 2)} / ${r.unit}`
          : (isQuote ? "Market quote needed" : "Rate TBD");
        const sharedTxt = shared.length ? ` · also supports ${shared.join(", ")}` : "";
        const sg = (!isVetoed && !isQuote) ? suggestDsrQty(r, corridorLenM) : null;
        const curQty = Number(state.dsrRows[idx]?.qty || 0);
        const sgHtml = sg
          ? (sg.qty > 0
            ? `<div class="cli-suggest"><span>Recommended qty: <strong>${esc(sg.qty)} ${esc(r.unit)}</strong> (${esc(sg.note)})</span>${curQty !== sg.qty ? `<button type="button" class="cli-use-btn" data-use-idx="${idx}" data-use-qty="${sg.qty}">Use ${sg.qty}</button>` : `<span class="cli-applied">Applied</span>`}</div>`
            : `<div class="cli-suggest is-opt"><span>Optional: ${esc(sg.note)}</span></div>`)
          : "";
        return `<div class="cost-line-item">
          <div>
            <div class="cli-name">${esc(r.intervention_label)}</div>
            <div class="cli-meta">${esc(r.item_code)} · ${esc(rateTxt)}${esc(sharedTxt)}</div>
            ${sgHtml}
          </div>
          <div class="cli-qty">
            <input type="number" min="0" step="any" data-sqty-idx="${idx}" value="${esc(curQty)}" aria-label="Quantity for ${esc(r.intervention_label)}" />
            <span class="cli-unit">${esc(r.unit)}</span>
          </div>
        </div>`;
      }).join("");

      const reviewBar = (!isVetoed && hasSuggestions)
        ? `<div class="cost-review-alert" role="note">
            <span><strong>⚠ Engineer review mandatory:</strong> Indicative qty (${Math.round(corridorLenM)} m) — verify on site.</span>
            <button type="button" class="cli-apply-all" data-apply-tid="${esc(tid)}">Apply suggested</button>
          </div>`
        : "";

      const html = `<article class="cost-card${hasActive ? " is-active" : ""}${isVetoed ? " is-vetoed" : (tx.status === "ELIGIBLE" ? " is-recommended" : "")}" data-cost-tid="${esc(tid)}">
        <div class="cost-card-head">
          <div>
            <div><span class="tx-id">${esc(tid)}</span> ${statusTag(tx.status)}</div>
            <h3 class="cost-card-title">${esc(tx.name)}</h3>
          </div>
          <div class="cost-card-sub">${esc(subTxt)}</div>
        </div>
        ${reviewBar}
        <div class="cost-line-list">${linesHtml || `<p class="caption" style="margin:0;">No mapped CPWD DSR items.</p>`}</div>
      </article>`;
      return { tid, status: tx.status, hasActive, html };
    };

    const allBuilt = COST_TX_ORDER.map(buildCard);
    const sortActiveFirst = (arr) => [...arr].sort((a, b) => Number(b.hasActive) - Number(a.hasActive));
    const eligible = sortActiveFirst(allBuilt.filter((c) => c.status === "ELIGIBLE"));
    const conditional = sortActiveFirst(allBuilt.filter((c) => c.status === "CONDITIONAL"));
    const vetoed = sortActiveFirst(allBuilt.filter((c) => c.status === "RED CARD"));
    const other = sortActiveFirst(allBuilt.filter((c) => !["ELIGIBLE", "CONDITIONAL", "RED CARD"].includes(c.status)));
    const condGroup = [...conditional, ...other];

    const holder = $("simpleTreatmentCosts");
    if (holder.contains(document.activeElement) && document.activeElement.hasAttribute("data-sqty-idx")) {
      // Keep the active input and caret when a cost request finishes while typing.
      allBuilt.forEach(({ tid, html }) => {
        const old = holder.querySelector(`.cost-card[data-cost-tid="${tid}"]`);
        if (!old) return;
        const tpl = document.createElement("template");
        tpl.innerHTML = html;
        const fresh = tpl.content.firstElementChild;
        old.className = fresh.className;
        old.querySelector(".cost-card-sub").textContent = fresh.querySelector(".cost-card-sub").textContent;
      });
      return;
    }

    const condOpenPrev = $("costCondDrawer")?.open;
    const vetoOpenPrev = $("costVetoDrawer")?.open;

    const nonDsrIds = ["T1", "T2"];
    const nonDsrRows = nonDsrIds.map((id) => scrMap[id]).filter(Boolean);
    const nonDsrVetoed = nonDsrRows.filter((t) => t.status === "RED CARD");
    const nonDsrStatusHtml = nonDsrRows.map((t) => {
      const reason = t.safety_reason || (t.status === "RED CARD" ? "Vetoed on this corridor." : "No direct CPWD DSR 2023 Ch.16 line item.");
      return `<div class="cost-line-item"><div><div class="cli-name">${esc(t.treatment_id)} · ${esc(t.name)}</div><div class="cli-meta">${esc(reason)}</div></div><div class="cli-qty">${statusTag(t.status)}</div></div>`;
    }).join("");

    const noteCard = `<article class="cost-card cost-note-card${nonDsrVetoed.length ? " is-vetoed" : ""}">
      <div class="cost-card-head">
        <div>
          <div><span class="tx-id">T1 / T2</span> <span class="tag t-der">NO DSR LINE ITEM</span></div>
          <h3 class="cost-card-title">Circular Humps &amp; Chicanes</h3>
        </div>
        <div class="cost-card-sub">N/A</div>
      </div>
      <div class="cost-line-list">
        ${nonDsrStatusHtml}
        <p class="caption" style="margin:6px 0 0;">No direct item in CPWD DSR 2023 Ch.16. Use verified state SoR rates in Advanced view if required on eligible ODR/PMGSY roads.</p>
      </div>
    </article>`;

    const sc = state.lastScreen?.counts;
    const totalElig = sc ? Number(sc.eligible ?? eligible.length) : eligible.length;
    const totalCond = sc ? Number(sc.conditional ?? condGroup.length) : condGroup.length;
    const totalVeto = sc ? Number(sc.red ?? vetoed.length) : vetoed.length;

    const bannerText = !state.lastScreen
      ? "Loading corridor screening results…"
      : totalElig
        ? `Showing ${totalElig} eligible solution${totalElig > 1 ? "s" : ""} recommended from your survey first. ${totalCond} conditional and ${totalVeto} vetoed option${totalVeto === 1 ? "" : "s"} are grouped below.`
        : `No solutions are finalized as Eligible yet (${totalCond} conditional, ${totalVeto} vetoed). Complete approach speeds and site checks to narrow recommendations.`;

    const sections = [];
    sections.push(`<div class="cost-priority-bar">
      <p>${esc(bannerText)}</p>
      <button type="button" class="text-link" id="costJumpTx">Review Treatments →</button>
    </div>`);

    if (eligible.length) {
      sections.push(`<section class="cost-group cost-group-rec" aria-label="Recommended treatments">
        <div class="cost-group-head"><h2>Recommended for this corridor</h2><span class="tag t-elig">${eligible.length} eligible</span></div>
        <div class="tx-cost-grid">${eligible.map((c) => c.html).join("")}</div>
      </section>`);
    }

    if (condGroup.length) {
      const condHasActive = condGroup.some((c) => c.hasActive);
      const nonDsrCond = nonDsrRows.length - nonDsrVetoed.length;
      const condBadgeTxt = nonDsrCond > 0 ? `${condGroup.length} DSR-mapped · ${nonDsrCond} non-DSR` : `${condGroup.length} pending checks`;
      if (!eligible.length) {
        sections.push(`<section class="cost-group" aria-label="Conditional treatments">
          <div class="cost-group-head"><h2>Conditional options</h2><span class="tag t-cond">${condBadgeTxt}</span></div>
          <div class="tx-cost-grid">${condGroup.map((c) => c.html).join("")}</div>
        </section>`);
      } else {
        const openAttr = (condOpenPrev ?? condHasActive) ? " open" : "";
        sections.push(`<details class="drawer-panel cost-drawer" id="costCondDrawer"${openAttr}>
          <summary>Conditional options — require site checks (${condGroup.length}${nonDsrCond > 0 ? ` DSR-mapped` : ""})</summary>
          <div class="drawer-body"><div class="tx-cost-grid">${condGroup.map((c) => c.html).join("")}</div></div>
        </details>`);
      }
    }

    const vetoHasActive = vetoed.some((c) => c.hasActive);
    const vetoOpenAttr = (vetoOpenPrev ?? vetoHasActive) ? " open" : "";
    const vetoCountTxt = totalVeto
      ? `${totalVeto} vetoed${nonDsrVetoed.length ? ` incl. ${nonDsrVetoed.map((t) => t.treatment_id).join("/")}` : ""}`
      : "T1/T2 notes";
    sections.push(`<details class="drawer-panel cost-drawer" id="costVetoDrawer"${vetoOpenAttr}>
      <summary>Vetoed &amp; non-DSR options — not recommended (${vetoCountTxt})</summary>
      <div class="drawer-body"><div class="tx-cost-grid">${vetoed.map((c) => c.html).join("")}${noteCard}</div></div>
    </details>`);
    sections.push(`<div class="next-step-bar">
      <p>Next step: review site photos and export the final A4 engineering PDF report.</p>
      <button type="button" class="btn btn-guide-next is-pulsing" id="costNextReport">Go to Report →</button>
    </div>`);

    holder.className = "cost-groups";
    holder.innerHTML = sections.join("");
    $("costJumpTx").onclick = () => switchTab("viewTreatments");
    if ($("costNextReport")) $("costNextReport").onclick = () => switchTab("viewReport");
    holder.querySelectorAll("[data-sqty-idx]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const idx = Number(inp.dataset.sqtyIdx);
        state.dsrRows[idx].qty = numOrNull(inp.value) ?? 0;
        // Sync advanced table input
        const advIn = document.querySelector(`#dsrTbody tr[data-idx="${idx}"] input[data-f="qty"]`);
        if (advIn) advIn.value = inp.value;
        clearTimeout(state.dsrTimer);
        state.dsrTimer = setTimeout(() => refreshDsrEstimate().catch(err => showBanner(err.message)), 180);
      });
    });
    holder.querySelectorAll("[data-use-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.useIdx);
        const qty = Number(btn.dataset.useQty);
        state.dsrRows[idx].qty = qty;
        const advIn = document.querySelector(`#dsrTbody tr[data-idx="${idx}"] input[data-f="qty"]`);
        if (advIn) advIn.value = String(qty);
        refreshDsrEstimate().catch(err => showBanner(err.message));
      });
    });
    holder.querySelectorAll("[data-apply-tid]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tid = btn.dataset.applyTid;
        const entries = assigned.get(tid) || [];
        let changed = 0;
        entries.forEach(({ r, idx }) => {
          const sg = suggestDsrQty(r, corridorLenM);
          if (sg && sg.qty > 0) {
            state.dsrRows[idx].qty = sg.qty;
            const advIn = document.querySelector(`#dsrTbody tr[data-idx="${idx}"] input[data-f="qty"]`);
            if (advIn) advIn.value = String(sg.qty);
            changed++;
          }
        });
        if (changed) {
          showToast(`Applied ${changed} indicative qty estimate(s) for ${tid} — engineer review mandatory before tendering.`);
          refreshDsrEstimate().catch(err => showBanner(err.message));
        }
      });
    });
  }

  function rateLabel() {
    const edited = state.dsrRows.some((r,i) => r.rate_inr !== state.boot.cpwd_dsr[i]?.rate_inr);
    const basis = state.rateFile ? "Imported schedule · " + state.rateFile : "Delhi base · CPWD DSR 2023 Civil / 2025 Electrical";
    return basis + (edited ? " · user-supplied or modified rates" : "");
  }

  async function refreshDsrEstimate() {
    const seq = ++state.costSeq;
    $("rateSource").innerHTML = `<strong>${esc(rateLabel())}</strong><button class="text-link" type="button" data-rates>Check CPWD sources ↗</button>`;
    const ci = Number($("costIndex").value) || 1.0;
    const cap = numOrNull($("budgetCap").value);
    $("ciAsmTag").classList.toggle("hidden", Math.abs(ci - 1.0) < 0.001);
    const resp = await apiJson("/api/dsr-estimate", {
      rows: activePrimaryRows(),
      context: getContext(),
      dsr_rows: state.dsrRows,
      sor_rows: state.sorRows,
      cost_index: ci,
      budget_cap_inr: cap,
      contingency_pct: Number($("pctCont").value) || 0,
      centages_pct: Number($("pctCent").value) || 0,
      gst_pct: Number($("pctGst").value) || 0,
    });
    if (seq !== state.costSeq) return;
    state.boqRows = resp.boq_rows;
    state.boqSummary = resp.boq_summary;
    state.sorRows = resp.sor_rows;

    resp.boq_rows.forEach((br, i) => {
      const a = $(`adj_${i}`), c = $(`cap_${i}`);
      if (a) a.textContent = br.adjusted_rate_inr !== null ? `₹${fmtInd(br.adjusted_rate_inr, 2)}` : "TBD";
      if (c) c.textContent = br.capital_total_inr !== null ? fmtInr(br.capital_total_inr) : "Quote TBD";
    });

    const bs = resp.boq_summary;
    const capVal = bs.capital_total_inr || 0;
    const pctUsed = cap > 0 ? clamp((capVal / cap) * 100, 0, 100) : 0;
    const capPrefix = bs.unquoted_nonzero_items.length ? "Partial DSR " : "";
    const lcTxt = bs.lifecycle_5yr_inr !== null ? fmtInr(bs.lifecycle_5yr_inr) : "Maintenance costs pending";
    let statusTxt = "No items yet", fillCls = "";
    if (bs.active_items > 0) {
      if (bs.unquoted_nonzero_items.length) { statusTxt = "Pending market quote"; }
      else if (cap === null) { statusTxt = "No budget cap entered"; }
      else if (bs.within_budget) { statusTxt = `Within cap (${fmtInr(cap - capVal)} remaining)`; fillCls = "ok"; }
      else { statusTxt = `Over cap by ${fmtInr(capVal - cap)}`; fillCls = "over"; }
    }

    $("costSummaryMeter").innerHTML = `<div class="budget-meter-box">
      <div class="meter-top">
        <div><span class="field-lbl" style="margin-bottom:0.1rem;">${esc(capPrefix)}Estimated works cost</span><span class="meter-total">${esc(fmtInr(bs.capital_total_inr))}</span></div>
        <div class="mono" style="font-size:0.78rem;font-weight:700;color:${fillCls === "over" ? "var(--veto)" : (fillCls === "ok" ? "var(--ok)" : "var(--ink-muted)")};">${esc(statusTxt)}</div>
      </div>
      <div class="meter-track" ${cap == null ? "hidden" : ""}><div class="meter-fill ${fillCls}" style="width:${pctUsed.toFixed(1)}%"></div></div>
      <div class="meter-meta">
        <span>${bs.active_items} active items</span>
        ${bs.active_items ? `<span>5-year cost · ${esc(lcTxt)}</span>` : ""}
      </div>
    </div>`;

    const warns = [];
    if (bs.unquoted_nonzero_items.length) warns.push(`<div class="note note-warn">NON_DSR_MARKET_RATE quote required: ${esc(bs.unquoted_nonzero_items.join(", "))} (enter verified quote in Advanced BoQ).</div>`);
    if (bs.vetoed_selected_items.length) warns.push(`<div class="note note-err">RED-CARD treatment selected: ${esc(bs.vetoed_selected_items.join(", "))}. Review Interventions before tendering.</div>`);
    state.dsrRows.forEach((dr) => {
      const base = state.boot.dsr_base_rates[String(dr.item_code || "").trim()];
      if (base !== undefined && dr.rate_inr !== null && Math.abs(dr.rate_inr - base) > 0.01) {
        warns.push(`<div class="note note-info">${esc(dr.item_code)} base rate edited (${base.toFixed(2)} → ${dr.rate_inr.toFixed(2)}).</div>`);
      }
    });
    $("dsrWarnings").innerHTML = warns.join("");

    renderSimpleCostCards();

    const ac = resp.abstract_cost;
    $("abstractCostArea").innerHTML = (ac.available && bs.active_items > 0 && (ac.contingency_pct > 0 || ac.centages_pct > 0 || ac.gst_pct > 0))
      ? `<div class="tbl-scroll"><table class="spec"><thead><tr><th>Line</th><th>%</th><th>Amount</th></tr></thead><tbody>
        <tr><td>A. Base Works Subtotal</td><td class="mono">—</td><td class="mono">${esc(fmtInr(ac.base_capital_inr))}</td></tr>
        <tr><td>B. Contingencies</td><td class="mono">${ac.contingency_pct.toFixed(2)}%</td><td class="mono">${esc(fmtInr(ac.contingency_inr))}</td></tr>
        <tr><td>C. Dept. / Work-Charged Centages</td><td class="mono">${ac.centages_pct.toFixed(2)}%</td><td class="mono">${esc(fmtInr(ac.centages_inr))}</td></tr>
        <tr><td>D. Subtotal Before GST</td><td class="mono">—</td><td class="mono">${esc(fmtInr(ac.subtotal_pre_gst_inr))}</td></tr>
        <tr><td>E. GST</td><td class="mono">${ac.gst_pct.toFixed(2)}%</td><td class="mono">${esc(fmtInr(ac.gst_inr))}</td></tr>
        <tr><td><strong>F. Grand Sanction Estimate</strong></td><td class="mono">—</td><td class="mono"><strong>${esc(fmtInr(ac.grand_total_inr))}</strong></td></tr>
      </tbody></table></div>`
      : `<p class="caption">Enter BoQ qty &gt; 0 and non-zero overhead percentages to generate PWD Abstract-of-Cost.</p>`;

    $("sorGateSum").textContent = `State schedule of rates (${resp.sor_summary.verified_rows}/${resp.sor_summary.total_rows} verified)`;
    $("sorPackagesArea").innerHTML = `<div class="tbl-scroll" style="margin-top:0.65rem;"><table class="spec"><thead><tr><th>Package</th><th>Items</th><th>Capital</th><th>5-Yr Lifecycle</th><th>Status</th></tr></thead><tbody>` +
      resp.optimizer.packages.map((p) => `<tr><td><strong>${esc(p.package)}</strong></td><td class="mono">${esc(p.treatment_ids.join(", ") || "None")}</td><td class="mono">${esc(fmtInr(p.capital_total_inr))}</td><td class="mono">${esc(fmtInr(p.lifecycle_5yr_inr))}</td><td>${esc(p.status_message)}</td></tr>`).join("") +
      `</tbody></table></div>`;
    renderReportSummary();
  }

  /* =========================================================================
     Report, Impact Models & Methodology
     ========================================================================= */
  function renderReportSummary() {
    const ctx = getContext();
    const d = state.lastDiag;
    const sc = state.lastScreen;
    const bs = state.boqSummary;
    const soName = $("soName").value.trim();
    const soOk = $("soVerified").checked;

    const speedSummary = (d && d.has_data)
      ? `<div class="val">V85 ${d.overall_v85.toFixed(1)} · n=${d.overall_n}</div><div class="sub">V50 ${d.overall_v50.toFixed(1)} · Mean ${d.overall_vmean.toFixed(1)} km/h</div>`
      : `<div class="val">0 readings</div><div class="sub">Waiting for observations</div>`;

    const txSummary = sc
      ? `<div class="val">${sc.counts.eligible} eligible · ${sc.counts.red} vetoed</div><div class="sub">${sc.counts.conditional} conditional · ${sc.speed_source_mode === "OBSERVED" ? "Measured approach" : sc.speed_source_mode === "CONTEXT_ESTIMATE" ? "Assumed speed" : "No approach speed"}</div>`
      : `<div class="val">—</div>`;

    const costSummary = bs
      ? `<div class="val">${esc(bs.active_items > 0 ? fmtInr(bs.capital_total_inr) : "No quantities")}</div><div class="sub">${esc(bs.lifecycle_5yr_inr !== null ? `5-yr: ${fmtInr(bs.lifecycle_5yr_inr)}` : "Maintenance costs pending")}</div>`
      : `<div class="val">—</div>`;

    $("reportSummarySheet").innerHTML = `<div class="summary-sheet">
      <div class="summary-sheet-top">
        <strong>Full survey summary</strong>
        <span class="mono" style="font-size:0.74rem;color:#506580;">${esc(ctx.road_class)} · ${esc(ctx.location_name || "Unspecified location")} · ${esc(ctx.chainage_or_gps || "Chainage TBD")}</span>
      </div>
      <div class="summary-grid">
        <div class="sum-block"><div class="lbl">Observed Speeds</div>${speedSummary}</div>
        <div class="sum-block"><div class="lbl">IRC Screening</div>${txSummary}</div>
        <div class="sum-block"><div class="lbl">DSR Capital</div>${costSummary}</div>
        <div class="sum-block"><div class="lbl">Site verification</div><div class="val">${soOk ? "Site Verified" : "Pending"}</div><div class="sub">${$("checkCount").textContent} site checks entered</div></div>
      </div>
      <div class="report-meta">${esc(soName)} · ${esc($("soDesig").value)} · ${esc($("office").value)}<br>Stretch ${esc(ctx.stretch_name)} · ${esc(activePrimaryLabel())} · ${esc(rateLabel())}</div>
    </div>`;
  }

  async function refreshImpact() {
    const seq = ++state.impactSeq;
    const pRows = activePrimaryRows();
    const basis = document.querySelector('input[name="speedBasis"]:checked').value;
    const useComp = $("useCompAfter").checked;
    const targetVa = numOrNull($("targetVa").value);

    const resp = await apiJson("/api/impact", {
      primary_rows: pRows,
      comp_rows: state.compRows,
      primary_label: activePrimaryLabel(),
      comp_label: state.compName || "Comparison",
      speed_basis: basis,
      target_v_after: targetVa,
      use_comp_after: useComp,
    });

    if (seq !== state.impactSeq) return;
    if (resp.comparison && resp.comparison.available) {
      const c = resp.comparison;
      const zCols = Object.keys(c.zone_compare_df[0] || {});
      $("comparisonArea").innerHTML = `<section class="report-block">
        <div class="section-hdr"><h2>Repeat Before / After Comparison</h2>${statusTag("OBSERVED")}</div>
        <div class="datum-strip">
          <div class="datum-cell"><div class="datum-lbl">&Delta;V85 (B &minus; A)</div><div class="datum-val">${c.delta_v85 >= 0 ? "+" : ""}${c.delta_v85.toFixed(1)}</div><div class="datum-sub">${c.v85_a.toFixed(1)} → ${c.v85_b.toFixed(1)} km/h</div></div>
          <div class="datum-cell"><div class="datum-lbl">&Delta;n</div><div class="datum-val">${c.delta_n >= 0 ? "+" : ""}${c.delta_n}</div><div class="datum-sub">A=${c.n_a} · B=${c.n_b}</div></div>
          <div class="datum-cell"><div class="datum-lbl">&Delta; max |&Delta;V85|</div><div class="datum-val">${c.delta_max_abs_lamm !== null ? `${c.delta_max_abs_lamm >= 0 ? "+" : ""}${c.delta_max_abs_lamm.toFixed(1)}` : "N/A"}</div><div class="datum-sub">Lamm consistency</div></div>
          <div class="datum-cell"><div class="datum-lbl">&Delta; Rebound</div><div class="datum-val">${c.delta_gateway_rebound !== null ? `${c.delta_gateway_rebound >= 0 ? "+" : ""}${c.delta_gateway_rebound.toFixed(1)}` : "N/A"}</div><div class="datum-sub">Core − Gateway</div></div>
        </div>
        ${c.warnings.map((w) => `<div class="note note-warn">${esc(w)}</div>`).join("")}
        <div class="tbl-scroll"><table class="spec dense"><thead><tr>${zCols.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${c.zone_compare_df.map((r) => `<tr>${zCols.map((h) => `<td class="mono">${esc(r[h] ?? "—")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
      </section>`;
    } else {
      $("comparisonArea").innerHTML = "";
    }

    const hasComp = Boolean(resp.comparison && resp.comparison.available);
    $("useCompWrap").classList.toggle("hidden", !hasComp);
    $("targetVaWrap").classList.toggle("hidden", !pRows.length || (hasComp && useComp));

    if (resp.nilsson && resp.nilsson.available) {
      const n = resp.nilsson;
      $("nilssonArea").innerHTML = `<div class="chart-box" style="margin-top:0.4rem;">
        <div class="chart-head">
          <span class="chart-title">Nilsson Power Model — Relative Fatal-Crash Estimate (n &isin; [3.6, 4.5])</span>
          <span class="tag t-asm">${esc(n.speed_basis_used || basis)}</span>
        </div>
        <div class="datum-strip" style="margin:0.5rem 0;">
          <div class="datum-cell"><div class="datum-lbl">V<sub>before</sub> &rarr; V<sub>after</sub></div><div class="datum-val" style="font-size:1.12rem;">${n.v_before_kmh.toFixed(1)} &rarr; ${n.v_after_kmh.toFixed(1)}</div><div class="datum-sub">${n.speed_change_pct >= 0 ? "+" : ""}${n.speed_change_pct.toFixed(1)}% speed change</div></div>
          <div class="datum-cell"><div class="datum-lbl">n = 3.6 (lower rural)</div><div class="datum-val" style="font-size:1.18rem;">${((n.ratio_n_3_6 - 1) * 100).toFixed(1)}%</div><div class="datum-sub">Sensitivity bound</div></div>
          <div class="datum-cell"><div class="datum-lbl">n = 4.1 (Elvik 2009)</div><div class="datum-val tone-accent" style="font-size:1.18rem;">${n.change_pct_elvik_4_1.toFixed(1)}%</div><div class="datum-sub">Rural best estimate</div></div>
          <div class="datum-cell"><div class="datum-lbl">n = 4.5 (upper rural)</div><div class="datum-val" style="font-size:1.18rem;">${((n.ratio_n_4_5 - 1) * 100).toFixed(1)}%</div><div class="datum-sub">Sensitivity bound</div></div>
        </div>
        ${renderNilssonBarSvg(n)}
        <p class="caption" style="margin-bottom:0;"><strong>${esc(n.mode_label)}.</strong> Formula: <code>(V_after / V_before)^n</code>. Note: Nilsson's Power Model is calibrated to arithmetic mean speed (V<sub>mean</sub>); V85 is an upper-tail proxy only.</p>
      </div>`;
    } else {
      $("nilssonArea").innerHTML = `<div class="empty-state" style="padding:1.1rem;"><h3>No impact estimate yet</h3><p style="margin-bottom:0;">A measured baseline and a repeat survey or explicit target are required. Leave the target blank to omit the estimate.</p></div>`;
    }

    $("whoChartBox").innerHTML = renderWhoSvg(resp.who_curve, resp.who_refs, []);
  }

  function failureIconSvg(cond) {
    if (cond.includes("Night")) {
      return `<svg class="nav-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z"/></svg>`;
    }
    if (cond.includes("Rain")) {
      return `<svg class="nav-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M16 13v6M8 13v6M12 15v6M20 12.5A4.5 4.5 0 0016.5 5a5.5 5.5 0 00-10.6 1.5A4 4 0 006 14h14"/></svg>`;
    }
    return `<svg class="nav-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20L9 4M20 20L15 4M12 7v2M12 12v2M12 17v3"/></svg>`;
  }

  function renderStaticSections() {
    const b = state.boot;

    const checks = [
      ["Night","Glare can hide a crossing. Check that both boundary marks are visible and record the light conditions."],
      ["Rain","Water can hide surface defects. Check drainage and wet grip before recommending a raised crossing."],
      ["Rural roads","Look for vehicles bypassing the road edge. Record shoulder condition, lighting and farm traffic."]
    ];
    $("failureModeArea").innerHTML = checks.map(([title,body]) => `<article class="failure-card">
      <div class="failure-head">${failureIconSvg(title)}<h3>${title}</h3></div><p>${body}</p></article>`).join("");
    const base = b.cpwd_dsr.filter(r=>!r.is_non_dsr);
    $("rateChecks").innerHTML=`<table class="spec"><thead><tr><th>Item</th><th>Base price</th><th>CPWD PDF</th><th>Mirror</th></tr></thead>
      <tbody>${base.map(r=>`<tr><td>${esc(r.item_code)}</td><td>${fmtInr(r.rate_inr,2)} / ${esc(r.unit)}</td>
      <td><a href="${esc(r.source_url)}" target="_blank" rel="noopener">${r.item_code.startsWith("16.") ? "Civil 2023" : "E&amp;M 2025"} · p. ${esc(r.pdf_page)}</a></td>
      <td><a href="${esc(r.mirror_url)}" target="_blank" rel="noopener">QuickBoQ</a></td></tr>`).join("")}</tbody></table>`;

    const refTable = (cats) => {
      const rows = b.official_refs.filter((r) => cats.includes(r.category));
      const linkCell = (u) => /^https?:\/\//i.test(String(u || "")) ? `<a href="${esc(u)}" target="_blank" rel="noopener">Open</a>` : esc(u || "—");
      return `<table class="spec dense"><thead><tr><th>Category</th><th>Reference</th><th>Key Value / Note</th><th>Date</th><th>Status</th><th>Source</th></tr></thead><tbody>` +
        rows.map((r) => `<tr><td>${esc(r.category)}</td><td>${esc(r.reference)}</td><td>${esc(r.value_or_note)}</td><td class="mono">${esc(r.date_or_year)}</td><td class="mono">${esc(r.verification_status)}</td><td>${linkCell(r.source_url)}</td></tr>`).join("") +
        `</tbody></table>`;
    };
    $("cpwdRefsTable").innerHTML = refTable(["CPWD DSR PDF", "CPWD Cost Index", "CPWD Regional CI", "Warranty / Life"]);
    $("morthRefsTable").innerHTML = refTable(["MoRTH Report PDF", "Policy Circular"]);

    const mMap = Object.fromEntries(b.morth_2023_2024.map((r) => [r.metric, r]));
    const mv = (name, dec = 0) => (mMap[name] && mMap[name].value_2024 !== null) ? fmtInd(mMap[name].value_2024, dec) : "—";
    $("morthLedger").innerHTML = `<div class="datum-strip">
      <div class="datum-cell"><div class="datum-lbl">2024 Accidents</div><div class="datum-val" style="font-size:1.18rem;">${mv("Total Road Accidents")}</div><div class="datum-sub">MoRTH Table 1.1</div></div>
      <div class="datum-cell"><div class="datum-lbl">2024 Fatalities</div><div class="datum-val tone-veto" style="font-size:1.18rem;">${mv("Total Fatalities (Persons Killed)")}</div><div class="datum-sub">Severity ${mv("Crash Severity (Deaths per 100 Accidents)", 1)} / 100</div></div>
      <div class="datum-cell"><div class="datum-lbl">Over-Speeding</div><div class="datum-val tone-accent" style="font-size:1.18rem;">${mv("Over-Speeding Share of Fatalities", 1)}%</div><div class="datum-sub">Rural share ${mv("Rural / Non-Urban Share of Fatalities", 1)}%</div></div>
      <div class="datum-cell"><div class="datum-lbl">Vulnerable Shares</div><div class="datum-val" style="font-size:1.05rem;">${mv("Two-Wheeler Share of Fatalities", 1)}% / ${mv("Pedestrian Share of Fatalities", 1)}%</div><div class="datum-sub">2W / Pedestrian (2024)</div></div>
    </div>`;

    $("morthFullTable").innerHTML = `<table class="spec dense"><thead><tr><th>Metric</th><th>Unit</th><th>2023</th><th>2024</th><th>verification_status</th><th>Source</th></tr></thead><tbody>` +
      b.morth_2023_2024.map((r) => `<tr><td>${esc(r.metric)}</td><td class="mono">${esc(r.unit)}</td><td class="mono">${r.value_2023 !== null ? esc(r.value_2023) : "—"}</td><td class="mono">${r.value_2024 !== null ? esc(r.value_2024) : "—"}</td><td class="mono">${esc(r.verification_status)}</td><td>${r.source_url ? `<a href="${esc(r.source_url)}" target="_blank" rel="noopener">morth.gov.in</a>` : "—"}</td></tr>`).join("") +
      `</tbody></table>`;

    $("formulasArea").innerHTML = `<div class="formula-grid">
      <div class="formula-card"><h4>Trap Speed &amp; Uncertainty</h4><div class="eq">v = (d / &Delta;t) &times; 3.6 &nbsp;[&Delta;t &plusmn; 0.2 s]</div><p>Warns when d &lt; 50 m and v &gt; 70 km/h. Upper bound is unbounded when &Delta;t &le; 0.2 s.</p></div>
      <div class="formula-card"><h4>Mean vs Median (V50) vs V85</h4><div class="eq">V50 = 50th pct &ne; V<sub>mean</sub> = &Sigma;v/n</div><p>Median resists outliers; arithmetic mean is Nilsson's basis; V85 is the 85th-percentile operating speed.</p></div>
      <div class="formula-card"><h4>Lamm Consistency &amp; Gateway Decay</h4><div class="eq">|&Delta;V85| &le; 10 Good · 10–20 Fair · &gt;20 Poor</div><p>Gateway Decay flags mid-village rebound when V85,Core &minus; V85,Gateway &gt; 10 km/h.</p></div>
      <div class="formula-card"><h4>5-Year Lifecycle Cost</h4><div class="eq">Cap + 5&times;O&amp;M + Repl (if cycle &le; 5 yr)</div><p>Blank O&amp;M/replacement values stay "Maintenance costs pending" and are never guessed.</p></div>
      <div class="formula-card"><h4>Nilsson Power Model</h4><div class="eq">F<sub>after</sub> / F<sub>before</sub> &approx; (V<sub>after</sub> / V<sub>before</sub>)<sup>n</sup></div><p>Rural screening range n &isin; [3.6, 4.5]; Elvik (2009) rural best estimate n = 4.1.</p></div>
      <div class="formula-card"><h4>Provenance Tags</h4><div class="eq">OBSERVED · SOURCED · DERIVED · ASSUMPTION</div><p>User estimates (pre-survey V85, cost index &ne; 1, overheads, target V<sub>after</sub>) are strictly tagged ASSUMPTION.</p></div>
    </div>`;

    $("citationsArea").innerHTML = `<ol class="citation-list">${b.citations.map((c) => `<li><strong>${esc(c.name)}:</strong> ${esc(c.ref)}</li>`).join("")}</ol>`;
  }

  /* =========================================================================
     Navigation & Drawer
     ========================================================================= */
  /* =========================================================================
     Shared-Element Spring Pill Animations (Framer-Motion-style layoutId)
     ========================================================================= */
  const motionRegistry = new WeakMap();
  const motionLastRect = new Map();
  function syncPill(container, selector = ".active", inset = 0, layoutKey = "") {
    if (!container) return;
    let rec = motionRegistry.get(container);
    const key = layoutKey || container.id || (container.classList.contains("nav-strip") ? "top-nav" : container.classList.contains("bottom-nav") ? "bottom-nav" : "");
    if (!rec) {
      const pill = document.createElement("span");
      pill.className = "motion-pill";
      pill.setAttribute("aria-hidden", "true");
      container.prepend(pill);
      rec = { pill, shown: false, selector, inset, key };
      motionRegistry.set(container, rec);
      container.classList.add("has-pill");
      if ("ResizeObserver" in window) {
        new ResizeObserver(() => positionPill(container)).observe(container);
      }
    }
    rec.selector = selector;
    rec.inset = inset;
    rec.key = key;
    positionPill(container);
  }
  function positionPill(container) {
    const rec = motionRegistry.get(container);
    if (!rec) return;
    const { pill, selector, inset, key } = rec;
    const active = container.querySelector(selector);
    const cRect = container.getBoundingClientRect();
    if (!active || cRect.width === 0 || cRect.height === 0) {
      pill.style.opacity = "0";
      rec.shown = false;
      return;
    }
    const aRect = active.getBoundingClientRect();
    if (aRect.width === 0 || aRect.height === 0) {
      pill.style.opacity = "0";
      rec.shown = false;
      return;
    }
    const x = aRect.left - cRect.left - container.clientLeft + inset;
    const y = aRect.top - cRect.top - container.clientTop + inset;
    const w = Math.max(0, aRect.width - inset * 2);
    const h = Math.max(0, aRect.height - inset * 2);
    const prev = !rec.shown && key ? motionLastRect.get(key) : null;
    if (!rec.shown) {
      pill.style.transition = "none";
      const start = prev || { x, y, w, h };
      pill.style.transform = `translate3d(${start.x}px, ${start.y}px, 0)`;
      pill.style.width = `${start.w}px`;
      pill.style.height = `${start.h}px`;
      pill.style.opacity = "1";
      void pill.offsetWidth;
      pill.style.transition = "";
      rec.shown = true;
      if (prev && (prev.x !== x || prev.y !== y || prev.w !== w || prev.h !== h)) {
        pill.style.transform = `translate3d(${x}px, ${y}px, 0)`;
        pill.style.width = `${w}px`;
        pill.style.height = `${h}px`;
      }
    } else {
      pill.style.opacity = "1";
      pill.style.transform = `translate3d(${x}px, ${y}px, 0)`;
      pill.style.width = `${w}px`;
      pill.style.height = `${h}px`;
    }
    if (key) motionLastRect.set(key, { x, y, w, h });
  }
  function syncAllMotionPills() {
    requestAnimationFrame(() => {
      syncPill(document.querySelector(".nav-strip"), ".nav-btn.active", 0, "top-nav");
      syncPill(document.querySelector(".bottom-nav"), ".bnav-btn.active", 4, "bottom-nav");
      document.querySelectorAll(".seg-row").forEach((row) => syncPill(row, ".seg-btn.active", 0));
    });
  }
  window.addEventListener("resize", () => syncAllMotionPills());

  function updateNextStepHighlight(tabId = state.activeTab) {
    const nextMap = {
      viewStopwatch: state.primaryCsvRows.length ? "viewCorridor" : null,
      viewCorridor: "viewTreatments",
      viewTreatments: "viewCost",
      viewCost: "viewReport",
      viewReport: null,
      viewSources: null,
    };
    const nextTab = nextMap[tabId] || null;
    document.querySelectorAll(".nav-btn, .bnav-btn").forEach((btn) => {
      btn.classList.toggle("is-next-step", !!nextTab && btn.dataset.tab === nextTab);
    });
  }

  function switchTab(tabId) {
    if (state.running || document.body.classList.contains("setup-mode")) return;
    state.activeTab = tabId;
    document.querySelectorAll(".view").forEach((v) => {
      const act = v.id === tabId;
      v.classList.toggle("active", act);
      v.hidden = !act;
    });
    document.querySelectorAll("[data-tab]").forEach((btn) => {
      const act = btn.dataset.tab === tabId;
      btn.classList.toggle("active", act);
      if (btn.getAttribute("role") === "tab") btn.setAttribute("aria-selected", String(act));
    });
    updateNextStepHighlight(tabId);
    syncAllMotionPills();
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function jumpToMethodology() {
    switchTab("viewSources");
  }

  async function refreshAll() {
    const seq = ++state.refreshSeq;
    updateHeaderChrome();
    renderCsvReport();
    $("pdfStatus").textContent = "";
    try {
      showBanner("");
      state.lastDiag = null;
      await refreshDiagnostics(true);
      if (seq !== state.refreshSeq) return;
      await refreshScreen();
      if (seq !== state.refreshSeq) return;
      await refreshDsrEstimate();
      if (seq !== state.refreshSeq) return;
      await refreshImpact();
      renderReportSummary();
    } catch (e) {
      if (seq === state.refreshSeq) showBanner(e.message);
    }
  }

  const DEMO_PHOTOS = [
    {
      url: "/demo-approach.jpg",
      label: "DEMO SAMPLE — Approach transition (replace with real site photo)",
      gps: "Demo illustration - no field GPS",
      notes: "Demo photo provided for testing PDF report export only. Not real field evidence.",
    },
    {
      url: "/demo-core.jpg",
      label: "DEMO SAMPLE — Village core corridor (replace with real site photo)",
      gps: "Demo illustration - no field GPS",
      notes: "Demo photo provided for testing PDF report export only. Not real field evidence.",
    },
  ];

  async function blobToB64(blob) {
    return await new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result || "").split(",")[1] || "");
      fr.onerror = () => reject(new Error("Could not read demo photo."));
      fr.readAsDataURL(blob);
    });
  }

  async function loadDemoPhotos({ silent = false } = {}) {
    try {
      const loaded = [];
      for (const spec of DEMO_PHOTOS) {
        const res = await fetch(spec.url);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const b64 = await blobToB64(await res.blob());
        loaded.push({
          label: spec.label,
          date: "",
          gps: spec.gps,
          notes: spec.notes,
          data_b64: b64,
          isDemo: true,
        });
      }
      const existingReal = state.photos.filter((p) => !p.isDemo);
      state.photos = [...loaded, ...existingReal].slice(0, 6);
      renderPhotos();
      if (!silent) showToast("Demo photos loaded for report-export testing.");
    } catch (err) {
      if (!silent) $("photoList").textContent = `Could not load demo photos: ${err.message}`;
    }
  }

  function haversineM(lat1, lon1, lat2, lon2) {
    const r = 6371000;
    const toRad = (d) => (d * Math.PI) / 180;
    const p1 = toRad(lat1), p2 = toRad(lat2);
    const dp = toRad(lat2 - lat1), dl = toRad(lon2 - lon1);
    const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return 2 * r * Math.asin(Math.min(1, Math.sqrt(a)));
  }

  function photoGeofenceM() {
    const m = state.marks || [];
    const span = m.length >= 2 ? Math.abs(Number(m[m.length - 1]) - Number(m[0])) : 150;
    return Math.max(500, Math.min(2000, (Number.isFinite(span) ? span : 150) + 350));
  }

  function fmtDistM(m) {
    return m >= 1000 ? `${(m / 1000).toFixed(2)} km` : `${Math.round(m)} m`;
  }

  function bytesToB64(u8) {
    let bin = "";
    const step = 0x8000;
    for (let i = 0; i < u8.length; i += step) {
      bin += String.fromCharCode(...u8.subarray(i, i + step));
    }
    return btoa(bin);
  }

  function b64ToBytes(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  function parseJpegExifAndPrepareApp1(arrayBuf) {
    const bytes = new Uint8Array(arrayBuf);
    if (bytes.length < 4 || bytes[0] !== 0xff || bytes[1] !== 0xd8) return { gps: null, date: "", app1: null };
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    let off = 2;
    while (off + 4 <= bytes.length) {
      if (bytes[off] !== 0xff) break;
      const marker = bytes[off + 1];
      if (marker === 0xda || marker === 0xd9) break;
      if ((marker >= 0xd0 && marker <= 0xd7) || marker === 0x01) { off += 2; continue; }
      const segLen = view.getUint16(off + 2, false);
      if (segLen < 2 || off + 2 + segLen > bytes.length) break;
      const isExif =
        marker === 0xe1 &&
        segLen >= 16 &&
        bytes[off + 4] === 0x45 && bytes[off + 5] === 0x78 &&
        bytes[off + 6] === 0x69 && bytes[off + 7] === 0x66 &&
        bytes[off + 8] === 0x00 && bytes[off + 9] === 0x00;
      if (isExif) {
        const app1 = bytes.slice(off, off + 2 + segLen);
        const av = new DataView(app1.buffer, app1.byteOffset, app1.byteLength);
        const tiff = 10;
        if (tiff + 8 > app1.length) return { gps: null, date: "", app1: null };
        const endianTag = av.getUint16(tiff, false);
        const le = endianTag === 0x4949;
        if (!le && endianTag !== 0x4d4d) return { gps: null, date: "", app1: null };
        if (av.getUint16(tiff + 2, le) !== 42) return { gps: null, date: "", app1: null };

        const readAscii = (relOff, count) => {
          const s = tiff + relOff;
          if (s < 0 || s + count > app1.length) return "";
          let out = "";
          for (let i = 0; i < count; i++) {
            const ch = app1[s + i];
            if (ch === 0) break;
            out += String.fromCharCode(ch);
          }
          return out.trim();
        };
        const readInlineAscii = (entryOff, count) => {
          if (count <= 4) {
            let out = "";
            for (let i = 0; i < count; i++) {
              const ch = app1[entryOff + 8 + i];
              if (ch === 0) break;
              out += String.fromCharCode(ch);
            }
            return out.trim();
          }
          return readAscii(av.getUint32(entryOff + 8, le), count);
        };
        const readDms = (relOff) => {
          const s = tiff + relOff;
          if (s + 24 > app1.length) return null;
          const parts = [];
          for (let i = 0; i < 3; i++) {
            const num = av.getUint32(s + i * 8, le);
            const den = av.getUint32(s + i * 8 + 4, le);
            if (!den) return null;
            parts.push(num / den);
          }
          return parts[0] + parts[1] / 60 + parts[2] / 3600;
        };

        const ifd0 = tiff + av.getUint32(tiff + 4, le);
        if (ifd0 + 2 > app1.length) return { gps: null, date: "", app1: null };
        const n0 = av.getUint16(ifd0, le);
        let gpsPtr = 0, exifPtr = 0, dtRaw = "";
        for (let i = 0; i < n0; i++) {
          const e = ifd0 + 2 + i * 12;
          if (e + 12 > app1.length) break;
          const tag = av.getUint16(e, le);
          const count = av.getUint32(e + 4, le);
          if (tag === 0x0112) {
            // Reset Orientation to 1 (normal) because canvas output is already upright.
            av.setUint16(e + 8, 1, le);
          } else if (tag === 0x8825) {
            gpsPtr = av.getUint32(e + 8, le);
          } else if (tag === 0x8769) {
            exifPtr = av.getUint32(e + 8, le);
          } else if (tag === 0x0132 && !dtRaw) {
            dtRaw = readInlineAscii(e, count);
          }
        }
        if (exifPtr && tiff + exifPtr + 2 <= app1.length) {
          const ep = tiff + exifPtr;
          const ne = av.getUint16(ep, le);
          for (let i = 0; i < ne; i++) {
            const e = ep + 2 + i * 12;
            if (e + 12 > app1.length) break;
            if (av.getUint16(e, le) === 0x9003) {
              dtRaw = readInlineAscii(e, av.getUint32(e + 4, le)) || dtRaw;
              break;
            }
          }
        }
        let date = "";
        const dm = dtRaw.match(/(\d{4}):(\d{2}):(\d{2})/);
        if (dm) date = `${dm[1]}-${dm[2]}-${dm[3]}`;

        let gps = null;
        if (gpsPtr && tiff + gpsPtr + 2 <= app1.length) {
          const gp = tiff + gpsPtr;
          const ng = av.getUint16(gp, le);
          let latRef = "", lonRef = "", latAbs = null, lonAbs = null;
          for (let i = 0; i < ng; i++) {
            const e = gp + 2 + i * 12;
            if (e + 12 > app1.length) break;
            const tag = av.getUint16(e, le);
            const count = av.getUint32(e + 4, le);
            if (tag === 0x0001) latRef = readInlineAscii(e, count).toUpperCase();
            else if (tag === 0x0003) lonRef = readInlineAscii(e, count).toUpperCase();
            else if (tag === 0x0002 && count === 3) latAbs = readDms(av.getUint32(e + 8, le));
            else if (tag === 0x0004 && count === 3) lonAbs = readDms(av.getUint32(e + 8, le));
          }
          if (latAbs !== null && lonAbs !== null && (latRef === "N" || latRef === "S") && (lonRef === "E" || lonRef === "W")) {
            const lat = latRef === "S" ? -Math.abs(latAbs) : Math.abs(latAbs);
            const lon = lonRef === "W" ? -Math.abs(lonAbs) : Math.abs(lonAbs);
            if (Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && (Math.abs(lat) > 1e-6 || Math.abs(lon) > 1e-6)) {
              gps = { lat, lon };
            }
          }
        }
        return { gps, date, app1 };
      }
      off += 2 + segLen;
    }
    return { gps: null, date: "", app1: null };
  }

  function spliceExifIntoJpegB64(canvasB64, app1) {
    if (!app1) return canvasB64;
    const out = b64ToBytes(canvasB64);
    if (out.length < 4 || out[0] !== 0xff || out[1] !== 0xd8) return canvasB64;
    const merged = new Uint8Array(2 + app1.length + (out.length - 2));
    merged[0] = 0xff;
    merged[1] = 0xd8;
    merged.set(app1, 2);
    merged.set(out.subarray(2), 2 + app1.length);
    return bytesToB64(merged);
  }

  function evaluatePhotoLocation(photo) {
    if (photo.isDemo) return { status: "demo", msg: "Demo illustration" };
    if (!photo.exifGps) {
      return { status: "missing", msg: "Missing EXIF GPS metadata" };
    }
    if (!pin || !Number.isFinite(pin.lat) || !Number.isFinite(pin.lon)) {
      return { status: "nopin", msg: `GPS ${photo.exifGps.lat.toFixed(5)}, ${photo.exifGps.lon.toFixed(5)} — set survey pin to verify` };
    }
    const dist = haversineM(pin.lat, pin.lon, photo.exifGps.lat, photo.exifGps.lon);
    const maxDist = photoGeofenceM();
    if (dist > maxDist) {
      return {
        status: "wrong",
        dist,
        maxDist,
        msg: `Wrong location: ${fmtDistM(dist)} from survey pin (max ${fmtDistM(maxDist)})`,
      };
    }
    return {
      status: "ok",
      dist,
      maxDist,
      msg: `GPS verified · ${fmtDistM(dist)} from pin`,
    };
  }

  function renderPhotos() {
    const count = state.photos.length;
    const hasDemo = state.photos.some((p) => p.isDemo);
    const issues = state.photos.map((p) => ({ p, check: evaluatePhotoLocation(p) }));
    const badItems = issues.filter((x) => x.check.status === "missing" || x.check.status === "wrong" || x.check.status === "nopin");
    const blocked = !count || badItems.length > 0 || !!state.exporting;

    $("photoCount").textContent = count
      ? `${count} / 6 attached${badItems.length ? ` · ${badItems.length} flagged` : (hasDemo ? " (demo)" : " · GPS verified")}`
      : "Required";
    $("photoList").textContent = count
      ? (badItems.length
          ? "Fix or remove flagged photos above before exporting the PDF."
          : (hasDemo
              ? "Demo sample photos active for export testing. Clear or attach geotagged real site photos for field submissions."
              : "All attached photos have verified EXIF GPS matching the survey pin."))
      : "Attach a geotagged JPG site photo (with EXIF GPS) or load demo photos to test PDF export.";
    if ($("demoPhotoBanner")) $("demoPhotoBanner").classList.toggle("hidden", !hasDemo);
    if ($("photoFlagBanner")) {
      $("photoFlagBanner").classList.toggle("hidden", !badItems.length);
      if (badItems.length) {
        $("photoFlagBanner").textContent = badItems
          .map((x) => `${x.p.label}: ${x.check.msg}`)
          .join(" | ") + " — PDF export is blocked until resolved.";
      }
    }
    $("photosGrid").innerHTML = issues.map(({ p: photo, check }, i) => {
      const cls = photo.isDemo ? "is-demo-photo" : (check.status === "ok" ? "" : "is-bad-photo");
      const badge = photo.isDemo
        ? `<span class="demo-pill">DEMO</span> `
        : (check.status === "ok"
            ? `<span class="gps-ok-pill">GPS OK</span> `
            : `<span class="gps-bad-pill">${check.status === "wrong" ? "WRONG LOCATION" : (check.status === "nopin" ? "PIN NEEDED" : "NO GPS")}</span> `);
      return `<figure class="${cls}"><img src="data:image/jpeg;base64,${photo.data_b64}" alt="${esc(photo.label)}"><figcaption>${badge}<b>${i ? "Photo " + (i + 1) : "Cover"}</b> · ${esc(photo.label)}<span class="photo-meta-line">${esc(check.msg)}</span></figcaption>
       <button class="text-link" type="button" data-remove="${i}">Remove</button></figure>`;
    }).join("");
    $("btnExportPdf").disabled = blocked;
    $("btnClearPhotos").hidden = !count;
    if ($("btnLoadDemoPhotos")) $("btnLoadDemoPhotos").hidden = hasDemo || count >= 6;
    $("btnAttachPhoto").disabled = count >= 6;
    if ($("exportHint")) {
      $("exportHint").textContent = badItems.length
        ? `Export blocked: ${badItems.length} photo${badItems.length > 1 ? "s" : ""} failed GPS location verification.`
        : (count
            ? (hasDemo
                ? `${count} photo${count > 1 ? "s" : ""} attached (including demo sample for testing). Export A4 PDF is ready.`
                : `${count} GPS-verified site photo${count > 1 ? "s" : ""} attached. Ready to export final A4 PDF.`)
            : "Preview a draft anytime. Attach at least 1 geotagged site photo (or load demo photos) to export the final A4 PDF.");
    }
    $("pdfStatus").textContent = "";
  }

  async function attachPhoto() {
    const input = $("photoFile"), file = input.files[0];
    const message = $("photoList");
    if (!$("phDate").reportValidity()) return;
    if (!file) { message.textContent = "Choose a geotagged JPG photo first."; return; }
    if (state.photos.length >= 6) return;
    if (!["image/jpeg", "image/png"].includes(file.type) || file.size > 25000000) {
      message.textContent = "Use a geotagged JPEG camera photo up to 25 MB."; return;
    }
    $("btnAttachPhoto").disabled = true;
    message.textContent = "Checking EXIF GPS location metadata…";
    const site = $("tStretch").value;
    let bitmap;
    try {
      const buf = await file.arrayBuffer();
      const exif = parseJpegExifAndPrepareApp1(buf);
      if (!exif.gps) {
        if ($("photoFlagBanner")) {
          $("photoFlagBanner").classList.remove("hidden");
          $("photoFlagBanner").textContent =
            "Upload blocked: this image has no GPS location metadata (EXIF). Turn on camera location tagging and retake on site (messaging apps strip GPS).";
        }
        message.textContent = "Blocked: missing required GPS location metadata (EXIF).";
        input.value = "";
        return;
      }

      bitmap = await createImageBitmap(file);
      if (site !== $("tStretch").value) throw new Error("Survey changed. Choose a photo again.");
      // Keep the image upright, resize under payload limits, and splice back the original EXIF GPS segment.
      const frame = document.createElement("canvas");
      const ctx = frame.getContext("2d");
      let b64;
      for (const bound of [1600, 1280, 960, 720]) {
        const scale = Math.min(1, bound / Math.max(bitmap.width, bitmap.height));
        frame.width = Math.max(1, Math.round(bitmap.width * scale));
        frame.height = Math.max(1, Math.round(bitmap.height * scale));
        ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, frame.width, frame.height);
        ctx.drawImage(bitmap, 0, 0, frame.width, frame.height);
        const rawB64 = frame.toDataURL("image/jpeg", 0.86).split(",")[1];
        b64 = spliceExifIntoJpegB64(rawB64, exif.app1);
        if (b64.length < 595000) break;
      }
      if (state.photos.some((p) => p.data_b64 === b64)) { message.textContent = "This photo is already attached."; return; }
      const autoZone = ($("swZone")?.value || "").trim();
      const autoLabel = `${autoZone ? autoZone + " — " : ""}Site photo ${state.photos.length + 1}`;
      const newPhoto = {
        label: $("phLabel").value.trim() || autoLabel,
        date: $("phDate").value || exif.date || new Date().toISOString().slice(0, 10),
        gps: `${exif.gps.lat.toFixed(6)}, ${exif.gps.lon.toFixed(6)}`,
        notes: $("phNotes").value.trim(),
        data_b64: b64,
        exifGps: exif.gps,
        isDemo: false,
      };
      state.photos.push(newPhoto);
      for (const id of ["photoFile", "phLabel", "phGps", "phNotes"]) $(id).value = "";
      renderPhotos();
      const chk = evaluatePhotoLocation(newPhoto);
      if (chk.status === "wrong" || chk.status === "nopin") {
        showToast(`Photo flagged: ${chk.msg}`, "undo");
      } else {
        showToast(`Photo verified (${fmtDistM(chk.dist)} from survey pin).`);
      }
    } catch {
      message.textContent = "Could not attach this photo. Check that the image opens and try again.";
    } finally {
      bitmap?.close();
      $("btnAttachPhoto").disabled = state.photos.length >= 6;
    }
  }

  function isKolkataLoaded() {
    return /zenodo\s*11235335|kolkata_webel_more/i.test(state.primaryCsvName || "");
  }

  function applyKolkataDemoSiteChecks() {
    if ($("ctxHgv")) $("ctxHgv").value = "12";
    if ($("ctxDemand")) {
      const hasMod = [...$("ctxDemand").options].some((o) => o.value === "Moderate");
      $("ctxDemand").value = hasMod ? "Moderate" : ($("ctxDemand").options[1]?.value || "");
    }
    const vals = {
      ctxLighting: "Yes", ctxDrainage: "Yes", ctxBypass: "No",
      ctxWet: "No", ctxCurve: "No", ctxWidth7m: "Yes", ctxGrid: "Yes",
    };
    for (const [id, v] of Object.entries(vals)) if ($(id)) $(id).value = v;
    if ($("demoChecksNote")) $("demoChecksNote").classList.remove("hidden");
    checkCount();
  }

  function clearKolkataDemoSiteChecks() {
    if ($("ctxHgv")) $("ctxHgv").value = "";
    if ($("ctxDemand")) $("ctxDemand").value = "";
    for (const id of Object.keys(checks)) if ($(id)) $(id).value = "";
    if ($("demoChecksNote")) $("demoChecksNote").classList.add("hidden");
    checkCount();
  }

  function syncKolkataUi() {
    const active = isKolkataLoaded();
    const n = state.primaryCsvRows.length;
    const loadBtn = $("btnLoadKolkataSetup");
    if (loadBtn) {
      loadBtn.textContent = active ? `✓ Loaded (${n} real rows)` : "Load the studied data";
      loadBtn.classList.toggle("btn-guide", !active);
      loadBtn.classList.toggle("is-pulsing", !active);
      loadBtn.classList.toggle("is-loaded", active);
    }
    const openBtn = $("openTimer");
    if (openBtn) {
      openBtn.classList.toggle("btn-primary", !active);
      openBtn.classList.toggle("btn-guide", active);
      openBtn.classList.toggle("is-pulsing", active);
    }
    if ($("btnClearKolkataSetup")) $("btnClearKolkataSetup").hidden = !active;
    if ($("kolkataSetupStatus")) {
      $("kolkataSetupStatus").textContent = active ? `✓ ${n} rows · 92 passes ready` : "";
    }
    if ($("setupScrollCue")) $("setupScrollCue").classList.toggle("hidden", !active);
    if ($("corrScrollCue")) $("corrScrollCue").classList.toggle("hidden", !n);
    const stripHtml = active
      ? `<strong>Loaded real dataset:</strong> ${n} 1Hz GNSS car probe timings (92 passes) from Webel More, Salt Lake Sector V, Kolkata — <a href="https://doi.org/10.5281/zenodo.11235335" target="_blank" rel="noopener">Zenodo 10.5281/zenodo.11235335 (CC BY 4.0) ↗</a> · <a href="https://github.com/aceacedey/Kolkata_Data_PMC_paper_TrafficCountEstimationUsingCrowdSourcedTrajectory" target="_blank" rel="noopener">GitHub source ↗</a>. Urban arterial mapped to <span class="nowrap"><code>NH</code>&nbsp;/&nbsp;<code>Footpath/Setback</code></span> with assumed demo site checks for screening.`
      : "";
    for (const id of ["corrSourceBanner", "repSourceBanner"]) {
      const el = $(id);
      if (el) {
        el.classList.toggle("hidden", !active);
        el.innerHTML = stripHtml;
      }
    }
    const swStrip = $("swLoadedStrip");
    if (swStrip) {
      swStrip.classList.toggle("hidden", !n);
      if (n) {
        const label = active
          ? `<strong>${n} real Kolkata GNSS rows loaded</strong> (92 linked passes) — ready to inspect.`
          : `<strong>${n} spreadsheet row${n === 1 ? "" : "s"} loaded</strong> — ready to inspect.`;
        swStrip.innerHTML = `<span>${label}</span><button type="button" class="btn btn-guide-next is-pulsing" id="swJumpCorridor">View Corridor analysis →</button>`;
        $("swJumpCorridor").onclick = () => switchTab("viewCorridor");
      } else {
        swStrip.innerHTML = "";
      }
    }
    updateNextStepHighlight();
  }

  async function loadKolkataSample() {
    const btn = $("btnLoadKolkataSetup");
    if (btn) btn.disabled = true;
    try {
      const data = await apiJson("/api/kolkata-sample");
      state.primaryCsvName = data.title || data.filename;
      state.primaryCsvRows = data.rows || [];
      state.primaryErrors = data.errors || [];
      state.primaryWarnings = data.warnings || [];
      state.primaryFlagged = data.flagged_count || 0;
      $("ctxLocation").value = data.location_name;
      autoPlace = data.location_name;
      $("tStretch").value = data.stretch_name;
      autoStretch = data.stretch_name;
      $("ctxRoadClass").value = data.road_class;
      autoRoadClass = data.road_class;
      updateRoadClassHint("Loaded as NH to satisfy enum gate (Webel More is an urban arterial intersection in Kolkata).");
      state.unit = "m";
      if ($("chainUnit")) $("chainUnit").value = "m";
      setMethod("marks", data.boundaries_m);
      state.marks = data.boundaries_m;
      readChainage();
      setPin(data.pin);
      applyKolkataDemoSiteChecks();
      saveSetup();
      renderCsvReport();
      syncKolkataUi();
      showToast("Studied data loaded (299 real rows · 9/9 demo site checks) — click Open stopwatch → below.");
      await refreshAll();
    } catch (err) {
      showBanner(`Could not load Kolkata sample: ${err.message}`);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function clearKolkataSample() {
    const wasKolkata = isKolkataLoaded();
    $("primaryCsvFile").value = "";
    state.primaryCsvName = "";
    state.primaryCsvRows = [];
    state.primaryErrors = [];
    state.primaryWarnings = [];
    state.primaryFlagged = 0;
    if (wasKolkata) clearKolkataDemoSiteChecks();
    renderCsvReport();
    syncKolkataUi();
    refreshAll();
  }

  function bindEvents() {
    bindSetup();
    bindTimer();
    if ($("btnLoadKolkataSetup")) $("btnLoadKolkataSetup").addEventListener("click", () => loadKolkataSample());
    if ($("btnClearKolkataSetup")) $("btnClearKolkataSetup").addEventListener("click", clearKolkataSample);
    if ($("btnScrollToOpenTimer")) $("btnScrollToOpenTimer").addEventListener("click", () => $("openTimer")?.scrollIntoView({ behavior: "smooth", block: "center" }));
    if ($("btnScrollToCorrNext")) $("btnScrollToCorrNext").addEventListener("click", () => $("corrNextTx")?.scrollIntoView({ behavior: "smooth", block: "center" }));
    syncKolkataUi();
    $("btnRetryApi").addEventListener("click", () => state.activeTab ? refreshAll() : location.reload());
    document.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    $("soNote").onchange = saveSetup;
    $("viewCost").addEventListener("input", () => {
      $("pdfStatus").textContent = "";
      ++state.costSeq;
    });
    ["includeSessionLogs", "confirmEst", "estV85", "soVerified"]
      .forEach((id) => $(id).addEventListener("change", () => refreshAll()));

    // Manual video timestamp
    ["vidMarkA", "vidMarkB", "vidDeltaT"].forEach((id) => $(id).addEventListener("input", updateVideoPreview));
    $("btnLogVideo").addEventListener("click", () => {
      const dt = numOrNull($("vidDeltaT").value);
      if (!dt || dt <= 0) return;
      const ma = $("vidMarkA").value.trim(), mb = $("vidMarkB").value.trim();
      const autoNote = (ma && mb) ? `Video marks ${ma} → ${mb}` : "";
      const notes = [$("vidNotes").value.trim(), autoNote].filter(Boolean).join(" | ");
      commitRun([makeReading(dt, runId(), true, notes)]);
      $("vidMarkA").value = ""; $("vidMarkB").value = ""; $("vidDeltaT").value = ""; $("vidNotes").value = "";
      updateVideoPreview();
    });
    $("btnClearVideo").addEventListener("click", () => {
      $("vidMarkA").value = ""; $("vidMarkB").value = ""; $("vidDeltaT").value = ""; $("vidNotes").value = "";
      updateVideoPreview();
    });

    // CSV import / export
    $("primaryCsvFile").addEventListener("change", async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      try {
        const fd = new FormData(); fd.append("file", f);
        const res = await fetch("/api/validate-csv", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        state.primaryCsvName = data.filename;
        state.primaryCsvRows = data.rows || [];
        state.primaryErrors = data.errors || [];
        state.primaryWarnings = data.warnings || [];
        state.primaryFlagged = data.flagged_count || 0;
        renderCsvReport();
        syncKolkataUi();
        refreshAll();
      } catch (err) {
        showBanner(`Primary spreadsheet validation failed: ${err.message}`);
      }
    });
    $("clearPrimaryCsv").addEventListener("click", clearKolkataSample);

    $("compCsvFile").addEventListener("change", async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      try {
        const fd = new FormData(); fd.append("file", f);
        const res = await fetch("/api/validate-csv", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        state.compName = data.filename;
        state.compRows = data.rows || [];
        state.compErrors = data.errors || [];
        if (state.compErrors.length) showBanner(`Comparison spreadsheet had ${state.compErrors.length} invalid row(s).`);
        renderCsvReport();
        refreshAll();
      } catch (err) {
        showBanner(`Comparison spreadsheet validation failed: ${err.message}`);
      }
    });
    $("clearCompCsv").addEventListener("click", () => {
      $("compCsvFile").value = "";
      state.compName = ""; state.compRows = []; state.compErrors = [];
      renderCsvReport();
      refreshAll();
    });

    if ($("btnLoadKolkata")) $("btnLoadKolkata").addEventListener("click", () => loadKolkataSample({ autoAdvance: false }));

    $("btnDownloadSessionCsv").addEventListener("click", () => {
      if (!state.sessionLogs.length) return;
      downloadXlsx({
        kind: "observations",
        rows: state.sessionLogs,
        stretch_name: $("tStretch").value.trim(),
        filename_stem: `${slug($("tStretch").value)}_observed`,
      }, `${slug($("tStretch").value)}_observed.xlsx`);
    });
    $("btnDownloadActiveCsv").addEventListener("click", () => {
      const rows = activePrimaryRows();
      if (!rows.length) return;
      downloadXlsx({
        kind: "observations",
        rows,
        stretch_name: $("tStretch").value.trim(),
        filename_stem: `${slug($("tStretch").value)}_combined_observed`,
      }, `${slug($("tStretch").value)}_combined_observed.xlsx`);
    });
    $("btnDownloadTemplate").addEventListener("click", () => {
      downloadXlsx({ kind: "template" }, "template_speed_trap.xlsx");
    });
    $("btnClearSession").addEventListener("click", () => {
      if (!state.sessionLogs.length) return;
      if (!window.confirm(`Clear all ${state.sessionLogs.length} locally saved stopwatch observations? Export Excel first if needed.`)) return;
      state.sessionLogs = [];
      applyLogs("Local readings cleared.");
    });

    // Cost view mode & controls
    $("costModeSimple").addEventListener("click", () => setCostMode("simple"));
    $("costModeAdvanced").addEventListener("click", () => setCostMode("advanced"));
    ["costIndex", "budgetCap", "pctCont", "pctCent", "pctGst"].forEach((id) => {
      $(id).addEventListener("input", () => {
        clearTimeout(state.dsrTimer);
        state.dsrTimer = setTimeout(() => refreshDsrEstimate().catch(err => showBanner(err.message)), 180);
      });
    });

    $("sorCsvFile").addEventListener("change", async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      try {
        const fd = new FormData(); fd.append("file", f);
        const res = await fetch("/api/parse-sor-csv", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Invalid rate schedule file");
        if (data.kind === "dsr") { state.rateFile = data.filename; state.dsrRows = data.rows; renderDsrEditorRows(); }
        else { state.sorRows = data.rows; renderSorTplRows(); }
        $("sorUploadMsg").textContent = `Loaded ${data.filename}`;
        await refreshDsrEstimate();
      } catch (err) {
        $("sorUploadMsg").textContent = `Error: ${err.message}`;
      }
    });
    $("btnDownloadBoq").addEventListener("click", () => {
      if (!state.boqRows.length) return;
      downloadXlsx({
        kind: "boq",
        rows: state.boqRows,
        cost_index: Number($("costIndex").value) || 1.0,
        contingency_pct: Number($("pctCont").value) || 0,
        centages_pct: Number($("pctCent").value) || 0,
        gst_pct: Number($("pctGst").value) || 0,
        rate_basis: rateLabel(),
      }, "speedwise_cpwd_dsr_boq.xlsx");
    });
    $("btnDownloadSorTpl").addEventListener("click", () => {
      if (!state.sorRows.length) return;
      downloadXlsx({ kind: "sor_template", rows: state.sorRows }, "state_sor_rates.xlsx");
    });

    renderPhotos();
    $("btnAttachPhoto").onclick=attachPhoto;
    if ($("btnLoadDemoPhotos")) $("btnLoadDemoPhotos").onclick = () => loadDemoPhotos();
    $("photosGrid").onclick=e=>{
      const btn=e.target.closest("[data-remove]");
      if (!btn) return;
      state.photos.splice(Number(btn.dataset.remove),1);
      renderPhotos();
    };
    $("btnClearPhotos").onclick=()=>{
      if (confirm("Remove all site photos from this report?")) { state.photos=[]; renderPhotos(); }
    };

    // Impact models
    document.querySelectorAll('input[name="speedBasis"]').forEach((r) => r.addEventListener("change", () => refreshImpact()));
    $("useCompAfter").addEventListener("change", () => refreshImpact());
    $("targetVa").addEventListener("input", () => {
      clearTimeout(state.impactTimer);
      state.impactTimer = setTimeout(() => refreshImpact(), 220);
    });

    // PDF Export
    let draftUrl;
    $("draftDialog").addEventListener("close",()=>{
      $("draftFrame").removeAttribute("src");
      $("draftLink").removeAttribute("href");
      if (draftUrl) URL.revokeObjectURL(draftUrl);
      draftUrl=null;
    });
    $("btnPreviewPdf").onclick = () => produceReport(true);
    $("btnExportPdf").onclick = () => produceReport(false);
    async function produceReport(preview) {
      if (document.querySelector("#viewCost input:invalid")) {
        $("pdfStatus").textContent = "Check the highlighted values under Cost before exporting.";
        return;
      }
      if (!preview && (!state.photos.length || state.photos.some((p) => { const s = evaluatePhotoLocation(p).status; return s !== "ok" && s !== "demo"; }))) return;
      state.exporting = true;
      $("btnPreviewPdf").disabled = true;
      $("pdfStatus").textContent = "Preparing survey report…";
      $("btnExportPdf").disabled = true;
      try {
        const res = await fetch(preview ? "/api/report-preview" : "/api/report-pdf", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            context: getContext(),
            primary_rows: activePrimaryRows(),
            comp_rows: state.compRows,
            primary_label: activePrimaryLabel(),
            comp_label: state.compName || "Comparison",
            dsr_rows: state.dsrRows,
            sor_rows: state.sorRows,
            rate_basis: rateLabel(),
            cost_index: Number($("costIndex").value) || 1.0,
            budget_cap_inr: numOrNull($("budgetCap").value),
            contingency_pct: Number($("pctCont").value) || 0,
            centages_pct: Number($("pctCent").value) || 0,
            gst_pct: Number($("pctGst").value) || 0,
            speed_basis: document.querySelector('input[name="speedBasis"]:checked').value,
            target_v_after: null,
            use_comp_after: $("useCompAfter").checked,
            signoff: {
              name: $("soName").value,
              designation: $("soDesig").value,
              office: $("office").value,
              verified: $("soVerified").checked,
              override_note: $("soNote").value,
            },
            photos: state.photos.map(({ isDemo, exifGps, ...rest }) => rest),
          }),
        });
        if (!res.ok) {
          let detail = `HTTP ${res.status}`;
          try { const j = await res.json(); detail = j.detail || detail; } catch {}
          throw new Error(detail);
        }
        const blob = await res.blob();
        if (preview) {
          draftUrl = URL.createObjectURL(blob);
          $("draftFrame").src=draftUrl;
          $("draftLink").href=draftUrl;
          $("draftNotice").textContent=state.photos.length ? "Close this preview to export the final PDF." : "Attach a site photo to enable final export.";
          $("pdfStatus").textContent="";
          $("draftDialog").showModal();
          return;
        }
        const fname = `SPEEDWISE_Brief_${slug($("ctxLocation").value || $("ctxRoadClass").value)}.pdf`;
        downloadBlob(blob, fname, "application/pdf");
        $("pdfStatus").textContent = `Downloaded ${fname} (${fmtInd(blob.size)} bytes).`;
      } catch (e) {
        $("pdfStatus").textContent = `PDF export failed: ${e.message}`;
      } finally {
        state.exporting=false;
        $("btnPreviewPdf").disabled=false;
        $("btnExportPdf").disabled = !state.photos.length || state.photos.some((p) => { const s = evaluatePhotoLocation(p).status; return s !== "ok" && s !== "demo"; });
      }
    }
  }

  async function init() {
    try {
      state.boot = await apiJson("/api/bootstrap");
      state.dsrRows = structuredClone(state.boot.cpwd_dsr);
      state.sorRows = state.boot.sor_template;
      restoreSetup();
      renderStaticSections();
      renderCsvReport();
      renderDsrEditorRows();
      renderSorTplRows();
      bindEvents();
      await loadDemoPhotos({ silent: true });
      if (!sessionStorage.getItem("sw_visit_ping")) {
        sessionStorage.setItem("sw_visit_ping", "1");
        fetch("/api/visit", { method: "POST" }).catch(() => {});
      }
    } catch (e) {
      showBanner(`Failed to initialize SPEEDWISE: ${e.message}`);
    }
  }

  init();
})();
