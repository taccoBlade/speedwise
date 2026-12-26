# Observed Speed-Trap Data Schema (`data/observed/`)

Place real, user-recorded roadside or fixed-video-timestamp speed-trap CSV files in this directory (for example: `stretch_a_nh_market_observed.csv`, `stretch_b_school_road_observed.csv`, or a post-treatment `after_observed.csv`).

**Do NOT put synthetic, placeholder, or simulated CSV files in this directory.**  
`template_speed_trap.csv` contains headers only (0 data rows) and is automatically ignored by the app's sidebar loader.

## Required Columns

| Column | Allowed values / format | Notes |
| --- | --- | --- |
| `stretch_name` | Non-empty text | Corridor/stretch identifier |
| `road_class` | `NH`, `SH`, `ODR`, `PMGSY` | Road classification |
| `zone` | `Upstream`, `Gateway`, `Settlement Core`, `Exit` | Longitudinal corridor zone |
| `direction` | `Approach`, `Departure` | Travel direction relative to settlement |
| `vehicle_class` | `Car/SUV`, `2W`, `HGV/Bus`, `Agri/3W/Cycle` | Observed vehicle class |
| `trap_length_m` | Numeric `> 0` (recommended `30` or `50`; use `50 m+` if speeds `> 70 km/h`) | Measured marker-to-marker trap length (metres) |
| `delta_t_s` | Numeric `> 0` | Elapsed time across trap (seconds) |
| `light_weather` | `Day/Clear`, `Night/Glare`, `Rain/Wet`, `Fog` | Survey condition tag |
| `vantage` | `Overbridge/Elevated`, `Footpath/Setback`, `Fixed Video Timestamp` | Safe observation vantage |

## Optional / Auto-Derived Columns

| Column | Notes |
| --- | --- |
| `record_id` | Auto-generated if omitted |
| `run_id` | Optional unique ID shared by the zone crossings for one vehicle pass. Leave it empty for unlinked readings. |
| `timestamp_iso` | ISO date/time (recommended for auditability) |
| `chainage_or_gps` | Chainage (e.g., `km 14+200`) or `lat, lon` |
| `video_or_photo_ref` | Reference filename/clip ID & timestamp (recommended for verification) |
| `notes` | Field remarks (e.g., cattle crossing, tractor platoon, glare) |
| `speed_kmh` | Recomputed live as `(trap_length_m / delta_t_s) × 3.6` |
| `v_low_kmh`, `v_high_kmh`, `error_pct` | Recomputed live using `±0.2 s` manual reaction-time error bound |
| `provenance` | Tagged `OBSERVED` for raw user-recorded trap logs |

## Field Safety Rule

Never stand beside live high-speed (`80+ km/h`) carriageway lanes. Record from a safe setback footpath, pedestrian overbridge, or fixed tripod/stationary phone video frame using known road-edge landmarks spaced `30–50 m+`.
