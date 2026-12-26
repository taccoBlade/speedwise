"""One-click ReportLab A4 PDF engineering brief exporter for SPEEDWISE."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from typing import Any

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    PageBreak,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from engine import (
    CITATION_LIST,
    format_indian_number,
)

NAVY = colors.HexColor("#0F223D")
SLATE = colors.HexColor("#334155")
LIGHT_BG = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")
EMERALD = colors.HexColor("#047857")
AMBER = colors.HexColor("#B45309")
CRIMSON = colors.HexColor("#B91C1C")
MUTED = colors.HexColor("#64748B")


def _pdf_safe(text: Any) -> str:
    """Normalize glyphs absent from ReportLab built-in Helvetica (WinAnsi)."""
    s = str(text if text is not None else "")
    replacements = {
        "₹": "INR ",
        "Δ": "delta ",
        "≤": "<=",
        "≥": ">=",
        "→": "->",
        "∈": "in",
        "−": "-",
        "≈": "~=",
        "·": "*",
        "×": "x",
        "“": '"',
        "”": '"',
        "’": "'",
    }
    for src, dst in replacements.items():
        s = s.replace(src, dst)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(_pdf_safe(text), style)


def _styled_table(data: list[list[Any]], col_widths: list[float], header_bg=NAVY) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), header_bg),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("FONTSIZE", (0, 1), (-1, -1), 7.5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),

                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return tbl


def build_pdf_brief(
    corridor_meta: dict[str, Any],
    diagnostics: dict[str, Any],
    screened_df: pd.DataFrame,
    sor_summary: dict[str, Any],
    optimizer_result: dict[str, Any],
    nilsson_info: dict[str, Any] | None = None,
    morth_df: pd.DataFrame | None = None,
    morth_2023_2024_df: pd.DataFrame | None = None,
    dsr_boq_df: pd.DataFrame | None = None,
    dsr_boq_summary: dict[str, Any] | None = None,
    abstract_cost: dict[str, Any] | None = None,
    signoff: dict[str, Any] | None = None,
    photos: list[dict[str, Any]] | None = None,
    observations: pd.DataFrame | None = None,
    draft: bool = False,
) -> bytes:
    """Create a paginated survey record with a cover, findings and evidence annexes."""
    buf = BytesIO()
    so, pictures, d = signoff or {}, photos or [], diagnostics
    draft = draft or not pictures
    w, h = A4
    left = 42
    width = w - left*2
    now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    issue = now.strftime("%d %B %Y")
    blue, teal = colors.HexColor("#10567C"), colors.HexColor("#006A60")
    ochre = colors.HexColor("#E09939")
    sky = colors.HexColor("#D8E9F6")
    site = str(corridor_meta.get("location_name") or "Location unspecified")
    road = "   /   ".join(str(corridor_meta.get(k) or "Unspecified") for k in ("road_class", "stretch_name"))
    span = str(corridor_meta.get("chainage_or_gps") or "Unspecified")
    marks = corridor_meta.get("boundaries_m") or []
    review = "Site checks confirmed by engineer" if so.get("verified") else "Site verification pending"
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=left-6, rightMargin=left-6, topMargin=66, bottomMargin=58,
        title=("DRAFT | " if draft else "")+f"Road speed survey | {site}", author=so.get("name") or "Speedwise",
        subject="Corridor observations, treatment screening and preliminary cost assessment",
    )

    def band(c, y):
        for i, col in enumerate([ochre, sky, teal]):
            c.setFillColor(col)
            c.rect(left+i*width/3, y, width/3+.1, 2.6, stroke=0, fill=1)

    def lines(c, value, x, y, span_w, size=13, bold=False, color=NAVY, max_h=40):
        # Wrap user data without interpreting it as ReportLab markup.
        while True:
            p = _p(value, ParagraphStyle("cover", fontName="Helvetica-Bold" if bold else "Helvetica",
                   fontSize=size, leading=size*1.18, textColor=color))
            _, ph = p.wrap(span_w, max_h)
            if ph <= max_h or size <= 7:
                break
            size -= 1
        p.drawOn(c, x, y-ph)

    def cover(c, _doc):
        c.saveState()
        c.setFillColor(NAVY)
        c.rect(0, h-302, w, 302, stroke=0, fill=1)
        c.setFont("Helvetica-Bold", 13)
        c.setFillColor(colors.white)
        c.drawString(left+34, h-51, "SPEEDWISE")
        # A bespoke road motif, consistent with the field app's mark.
        c.setLineWidth(1.8)
        c.setStrokeColor(ochre)
        c.arc(left,h-60,left+26,h-34,0,180)
        c.setStrokeColor(colors.white)
        c.line(left+4,h-59,left+12,h-43)
        c.line(left+22,h-59,left+14,h-43)
        c.setLineWidth(1.2)
        c.line(left+13,h-58,left+13,h-53)
        c.line(left+13,h-49,left+13,h-46)
        c.setFont("Helvetica", 10)
        c.setFillColor(sky)
        c.drawRightString(w-left, h-51, "DRAFT    /    FOR PREVIEW ONLY" if draft else "ROAD SAFETY    /    FIELD SURVEY")
        band(c, h-69)
        c.setFont("Helvetica-Bold", 46)
        c.setFillColor(colors.white)
        c.drawString(left-1, h-135, "Road speed")
        c.drawString(left-1, h-184, "survey report")
        c.setFont("Helvetica", 13)
        c.setFillColor(sky)
        c.drawString(left, h-216, "Corridor assessment and treatment review")
        # Show a panoramic detail on the cover. The register keeps the full frame.
        top, height = h-244, 222
        if pictures:
            img = ImageReader(BytesIO(pictures[0]["bytes"]))
            iw, ih = img.getSize()
            scale = max(width / iw, height / ih)
            c.saveState()
            clip = c.beginPath()
            clip.rect(left, top-height, width, height)
            c.clipPath(clip, stroke=0)
            c.drawImage(img, left+(width-iw*scale)/2, top-height+(height-ih*scale)/2,
                        iw*scale, ih*scale, mask="auto")
            c.restoreState()
            is_demo = "DEMO SAMPLE" in str(pictures[0].get("label") or "").upper()
            if is_demo:
                badge = "DEMO ILLUSTRATION - NOT FIELD EVIDENCE"
                bw = c.stringWidth(badge, "Helvetica-Bold", 7.2) + 16
                c.setFillColor(colors.HexColor("#12161C"))
                c.rect(w - left - bw - 10, top - height + 10, bw, 18, fill=1, stroke=0)
                c.setStrokeColor(colors.HexColor("#E67E22"))
                c.setLineWidth(0.9)
                c.rect(w - left - bw - 10, top - height + 10, bw, 18, fill=0, stroke=1)
                c.setFillColor(colors.HexColor("#F8F9FA"))
                c.setFont("Helvetica-Bold", 7.2)
                c.drawString(w - left - bw - 2, top - height + 16.5, badge)
            c.setFont("Helvetica", 8)
            c.setFillColor(SLATE)
            c.drawRightString(
                w - left,
                top - height - 14,
                "PHOTO 01    /    Demo illustration for export testing only"
                if is_demo
                else "PHOTO 01    /    Full frame in photo register",
            )
        else:
            c.setFillColor(LIGHT_BG)
            c.rect(left, top-height, width, height, fill=1, stroke=0)
            lines(c, "Working draft   /   Site photograph pending", left+18, top-94, width-40, 15)
        lines(c, site, left, h-505, width, 25, True, max_h=57)
        lines(c, road, left, h-565, width, 13, color=blue, max_h=32)
        lines(c, "Chainage   "+span, left, h-599, width, 12, color=SLATE, max_h=28)
        c.setStrokeColor(BORDER)
        c.line(left, 196, w-left, 196)
        for i, (key, val) in enumerate([("PREPARED BY", so.get("name")), ("DESIGNATION", so.get("designation")),
                                       ("OFFICE", so.get("office")), ("ISSUED", issue)]):
            x, y = left+(i%2)*width/2, 178-(i//2)*61
            lines(c, key, x, y, width/2, 8, True, blue)
            lines(c, val or "Unspecified", x, y-14, width/2-12, 12, True, max_h=38)
        c.setStrokeColor(BORDER)
        c.line(left, 53, w-left, 53)
        lines(c, review, left, 39, width/2, 9, True, teal if so.get("verified") else AMBER)
        c.setFillColor(SLATE)
        c.setFont("Helvetica", 9)
        c.drawRightString(w-left, 31, "DRAFT    /    PREVIEW ONLY" if draft else "For engineering review")
        c.restoreState()

    def running(c, obj):
        c.saveState()
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(left, h-38, "SPEEDWISE    /    ROAD SPEED SURVEY")
        c.setFont("Helvetica", 9)
        if draft:
            c.setFont("Helvetica-Bold", 10)
            c.setFillColor(CRIMSON)
        c.drawRightString(w-left, h-38, "DRAFT    /    PREVIEW ONLY" if draft else issue)
        band(c, h-51)
        c.setStrokeColor(BORDER)
        c.line(left, 45, w-left, 45)
        c.setFillColor(SLATE)
        c.setFont("Helvetica", 8.5)
        c.drawString(left, 28, ("DRAFT    /    " if draft else "Field survey    /    ")+review)
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 9)
        c.drawRightString(w-left, 28, f"PAGE    {obj.page:02d}")
        c.restoreState()

    def style(size, color=SLATE, bold=False, space=0, keep=False):
        return ParagraphStyle("survey", fontName="Helvetica-Bold" if bold else "Helvetica",
                              fontSize=size, leading=size*1.32, textColor=color,
                              spaceAfter=space, keepWithNext=keep)

    body = style(10.3, space=7)
    small = style(9, space=6)
    story = [Spacer(1, 1), PageBreak()]

    def heading(no, text, sub, new=True):
        if new:
            story.append(PageBreak())
        story.append(_p(f"{no}    {text}", style(22, NAVY, True, 7, True)))
        story.append(_p(sub, style(10.5, SLATE, False, 14, True)))

    def subhead(title):
        story.extend([Spacer(1, 6), _p(title, style(13, blue, True, 6, True))])

    def table(headers, rows, ratios, size=9, pad=5, highlights=False):
        content = [[_p(v, style(max(8, size-.3), colors.white, True)) for v in headers]]
        for row in rows:
            output = []
            for k,v in enumerate(row):
                tone = {"RED CARD": CRIMSON, "CONDITIONAL": AMBER, "ELIGIBLE": EMERALD}.get(str(v), NAVY if k==0 else SLATE)
                output.append(_p(v, style(size, tone, k==0 or (highlights and k==1))))
            content.append(output)
        tbl = _styled_table(content, [width*k/sum(ratios) for k in ratios])
        tbl.setStyle(TableStyle([
            ("TOPPADDING", (0,0), (-1,-1), pad), ("BOTTOMPADDING", (0,0), (-1,-1), pad),
            ("LINEBELOW", (0,0), (-1,-1), .3, BORDER),
        ]))
        story.extend((tbl, Spacer(1,9)))

    def number(v, precision=1, missing="—"):
        return format_indian_number(float(v), decimals=precision) if v is not None and pd.notna(v) else missing

    def amount(v):
        return number(v, 2, "Quote due")

    heading("01", "Survey findings", f"{site}   /   {road}   /   {span}", False)
    if corridor_meta.get("gps_position"):
        story.append(_p(f"Device location    {corridor_meta['gps_position']}    (reported accuracy)", small))
    if d.get("has_data"):
        table(["Zone readings", "Mean speed", "Median (V50)", "V85"],
              [[int(d["overall_n"])] + [number(d[k])+" km/h" for k in ("overall_vmean","overall_v50","overall_v85")]],
              [1,1,1,1], size=12, pad=8)
        story.append(_p("The mean is the arithmetic average. V50 is the middle speed. V85 is the speed at or below which about 85% of readings fall. One vehicle can contribute several zone readings.", body))
    else:
        story.append(_p("No speed readings were submitted. The site assessment remains provisional.", body))
    subhead("Linear Layout   /   Upstream to downstream")
    zones = ("Upstream","Gateway","Settlement Core","Exit")
    zr = {str(z.zone): z for _,z in d["zone_summary"].iterrows()} if d.get("has_data") else {}
    zone_rows = []
    for n,key in enumerate(zones):
        seg = f"{marks[n]} to {marks[n+1]}" if len(marks)==5 else "—"
        r = zr.get(key)
        stats = [int(r["n"]), number(r["v_mean"]), number(r["v50"]), number(r["v85"]), number(r["mean_err_pct"])] if r is not None else [0, "—", "—", "—", "—"]
        zone_rows.append([key,seg,*stats])
    table(["Zone","Marks (m)","Count","Mean","V50","V85","Error (%)"],zone_rows,[21,23,10,12,10,10,14],size=9.3,pad=6)
    story.append(_p("Speeds use km/h. Error is the average estimated timing uncertainty with a +/-0.2 second timing bound. A dash means the result is unavailable. Each zone uses its own sample.",small))
    if d.get("has_data"):
        conditions = ", ".join(f"{key} ({value})" for key,value in d.get("weather_split",{}).items())
        if conditions:
            story.append(_p("Observation conditions    "+conditions, small))
        for key in ("gateway_decay","inter_class_gap"):
            note = d.get(key,{}).get("status_message")
            if note:
                story.append(_p(note,small))
        transitions = [f"{t['from_zone']} to {t['to_zone']}  {t['delta_v85']:+.1f} km/h ({t['rating']})" for t in d.get("lamm_transitions",[])]
        if transitions:
            story.append(_p("V85 changes    " + "   /   ".join(transitions),small))
        for msg in d.get("honesty_warnings",[]):
            story.append(_p(msg,style(9,AMBER,False,4)))
    subhead("Recorded site conditions")
    def check(key):
        val = corridor_meta.get(key)
        if val is None:
            return "Unknown"
        if isinstance(val, bool):
            return "Yes" if val else "No"
        return str(val)
    table(["Site condition","Entry","Site condition","Entry"],[
        ["Street lighting",check("lighting_present"),"Adequate drainage",check("cross_drainage_ok")],
        ["Shoulder bypass risk",check("unpaved_shoulder_bypass"),"Wet surface",check("surface_wet_monsoon")],
        ["Approach on curve",check("approach_on_curve"),"Carriageway at least 7 m",check("carriageway_width_ok_7m")],
        ["Reliable grid power",check("grid_power_available"),"Pedestrian demand",check("school_ped_demand")],
    ],[32,17,34,17],pad=4)
    story.append(_p("Heavy vehicles and buses    "+(check("hgv_pct")+"%" if corridor_meta.get("hgv_pct") is not None else "Unknown"),small))

    heading("02", "Treatment review", "Nine shortlisted measures for the corridor. Red cards exclude a measure under the recorded conditions. Conditional measures need further checks. Eligibility requires engineering review.")
    mode = corridor_meta.get("speed_source_mode")
    v85 = corridor_meta.get("approach_v85")
    source = "Measured approach" if mode=="OBSERVED" else "Assumed approach"
    story.append(_p(f"{source} V85    {number(v85)} km/h    /    {corridor_meta.get('speed_zone') or ''}"
                    if v85 is not None else "Approach speed unavailable. Screening remains provisional.",small))
    zone_tx = {"Upstream": ("T4","T5","T7"), "Gateway": ("T4","T5","T6","T9"),
               "Settlement Core": ("T1","T2","T3","T6","T8","T9"), "Exit": ("T5","T9")}
    statuses = {r["treatment_id"]: r["status"] for _,r in screened_df.iterrows()}
    options = [", ".join(k for k in zone_tx[z] if statuses.get(k) in ("ELIGIBLE","CONDITIONAL")) or "None" for z in zones]
    table(zones,[options],[1,1,1,1],size=9)
    rows = [[r["treatment_id"]+"   "+r["name"],r["status"],r["safety_reason"],r["compliant_alternative"]] for _,r in screened_df.iterrows()]
    table(["Measure","Decision","Reason","Alternative or action"],rows,[24,15,30,31],size=8.3,pad=4.5,highlights=True)
    story.append(_p("Confirm current IRC clauses, road authority restrictions, geometry, drainage and sight distance before detailed design.",small))

    heading("03", "Cost assessment", "Preliminary estimate in Indian rupees. Quantities and any adjustments are supplied by the engineer.")
    bs = dsr_boq_summary or {}
    basis = corridor_meta.get("rate_basis") or "CPWD Delhi base schedule"
    ci = float(bs.get("cost_index",1))
    budget = bs.get("budget_cap_inr",optimizer_result.get("budget_cap_inr"))
    story.append(_p(basis, body))
    story.append(_p(f"Cost Index: {ci:.2f}  ({'engineer assumption' if ci != 1 else 'unchanged base rates'})     /     Planning limit    {amount(budget) if budget is not None else 'Unspecified'}", body))
    active = [] if dsr_boq_df is None else [r for _,r in dsr_boq_df.iterrows() if float(r.get("qty") or 0)>0]
    partial = bool(bs.get("unquoted_nonzero_items"))
    subhead("Bill of quantities")
    if active:
        cost_rows = [[r["item_code"],r["intervention_label"],str(r["unit"]),f"{r['qty']:g}",
                      amount(r["rate_inr"]),amount(r["adjusted_rate_inr"]),amount(r["capital_total_inr"])] for r in active]
        table(["Code","Item","Unit","Qty","Base rate","Applied","Total"],cost_rows,[11,32,7,9,13,13,15],size=8.4)
        lifecycle = bs.get("lifecycle_5yr_inr")
        story.append(_p(("Partial cost" if partial else "Works cost")+"    "+amount(bs.get("capital_total_inr"))+
                        "     /     "+("Five-year cost    "+amount(lifecycle) if lifecycle is not None else "Capital Only. Maintenance or replacement inputs pending."),body))
        if partial:
            story.append(_p("Unpriced items require quotations. No complete budget comparison is available.",style(10, AMBER, True, 7)))
        if bs.get("vetoed_selected_items"):
            story.append(_p("Review excluded measures before using these quantities. "+", ".join(bs["vetoed_selected_items"]),style(10, CRIMSON, True, 7)))
        a = abstract_cost or {}
        if a.get("available") and not partial:
            subhead("Abstract of Cost")
            table(["Component","Rate","Amount (INR)"],[
                ["Measured works","—",amount(a["base_capital_inr"])],
                ["Contingencies",number(a["contingency_pct"],2)+"%",amount(a["contingency_inr"])],
                ["Departmental charges",number(a["centages_pct"],2)+"%",amount(a["centages_inr"])],
                ["Subtotal before GST","—",amount(a["subtotal_pre_gst_inr"])],
                ["GST",number(a["gst_pct"],2)+"%",amount(a["gst_inr"])],
                ["Grand Sanction Estimate","—",amount(a["grand_total_inr"])],
            ], [56,17,27])
            story.append(_p("These figures are for review. Formal sanction is pending.",small))
    else:
        story.append(_p("No work quantities entered. The estimate remains open until measured quantities are available.",body))
    subhead("State schedule of rates")
    verified = sor_summary.get("verified_rows",0)
    story.append(_p(f"{verified} of {sor_summary.get('total_rows',0)} template items verified. Delhi schedule prices are separate from state rates. Check local amendments, scope and the cost index base year.",body))
    if verified:
        table(["Package","Measures","Capital","Five years","Assessment"],
              [[p["package"],", ".join(p["treatment_ids"]) or "—",number(p["capital_total_inr"],2),
                number(p["lifecycle_5yr_inr"],2), p["status_message"]] for p in optimizer_result.get("packages",[])],
              [18,16,14,14,38],size=8.4)
    subhead("Rate references")
    story.append(_p("The 18 original item codes, billing units and prices were matched to the CPWD Delhi Schedule of Rates. This check excludes imported or edited rates, quantities and later amendments.",small))
    for title, filename in [("Civil 2023, Volume II   /   Chapter 16", "DSR_Vol_2_Civil.pdf"),
                            ("Electrical and mechanical 2025   /   Chapters 8 and 12","DSR_EM_2025.pdf")]:
        story.append(Paragraph(f'<link href="https://cpwd.gov.in/WriteReadData/Publication/{filename}" color="#115991"><u>{title}    (CPWD PDF)</u></link>',small))

    heading("04", "Field review", "On-site checks and limits of the assessment. Review conditions before recommending work.")
    table(["Setting","What can go wrong","Check on site"],[
        ["Night","Glare can obscure a boundary crossing.","Confirm visibility of both marks. Record lighting conditions."],
        ["Rain","Standing water can hide defects and reduce grip.","Check drainage and wet grip before proposing a raised surface."],
        ["Rural roads","A vehicle may bypass a measure on the shoulder.","Check bypass paths, shoulder condition, farm traffic and lighting."]
    ],[16,37,47],size=9.6,pad=7)
    subhead("Engineering review")
    story.append(_p("    /    ".join(str(v) for v in [so.get("name"),so.get("designation"),so.get("office")] if v) or "Engineer details pending.",body))
    story.append(_p(review,style(10,teal if so.get("verified") else AMBER,True,6)))
    story.append(_p(so.get("override_note") or "No additional field notes supplied.",body))
    subhead("How to interpret the measurements")
    story.append(_p("Speed equals distance in metres divided by elapsed seconds, multiplied by 3.6. Each observation retains its own distance. Changes in V85 compare zones and can reflect different samples.",body))
    story.append(_p("Short timings magnify reaction error. Check very short runs against the field record. A small sample may give an unstable estimate of the 85th percentile.",body))
    subhead("Research context")
    story.append(_p("A vehicle's measured travel speed does not establish its impact speed in a crash. The pedestrian risk curve in the application describes published collision data. It cannot establish fatalities or lives saved on this road.",body))
    if nilsson_info and nilsson_info.get("available") and str(nilsson_info.get("mode_label","")).startswith("OBSERVED "):
        n = nilsson_info
        story.append(_p(f"Survey comparison    {n['speed_basis_used']}    {n['v_before_kmh']:.1f} to {n['v_after_kmh']:.1f} km/h. "
                        f"Speed change {n['speed_change_pct']:+.1f}%. The Nilsson model estimates a relative fatal-crash change of "
                        f"{n['change_pct_min']:+.1f}% to {n['change_pct_max']:+.1f}% across exponents 3.6 to 4.5. "
                        "It uses the ratio of after to before speeds raised to each exponent. It was calibrated for mean speed. V85 is a proxy. Check comparability of surveys. No crash outcome has been measured.",small))
    else:
        story.append(_p("No comparable repeat survey was selected. No modelled change is reported.",small))

    if pictures:
        for i,photo in enumerate(pictures):
            if i % 2 == 0:
                heading("A", "Site photo register", "Photos and captions are supplied by the engineer. Retain original files for independent verification.")
            im = Image(BytesIO(photo["bytes"]))
            slot_height = 453 if i%2==0 and i+1==len(pictures) else 195
            factor = min(width/im.drawWidth,slot_height/im.drawHeight)
            im.drawWidth *= factor
            im.drawHeight *= factor
            im.hAlign="LEFT"
            content = [im, Spacer(1,7), _p(f"{i+1:02d}    {photo.get('label') or 'Site photo'}",style(11,NAVY,True,4))]
            meta = "     /     ".join(str(photo.get(k)) for k in ("date","gps") if photo.get(k))
            if meta:
                content.append(_p(meta,small))
            if photo.get("notes"):
                content.append(_p(photo["notes"],small))
            content.append(Spacer(1,14))
            story.append(KeepTogether(content))

    if d.get("has_data"):
        heading("B", "Observation log", "Matching run IDs link sections timed for the same vehicle. Approach follows upstream to exit. Departure follows the reverse order. A dash indicates a missing field.")
        logs = []
        data = observations if observations is not None else d["filtered_df"]
        for _, r in data.iterrows():
            logs.append([r.get("record_id") or "—",r.get("run_id") or "—",r["direction"],r["vehicle_class"],r["zone"],
                         r.get("chainage_or_gps") or "—",f"{r['trap_length_m']:g}",f"{r['delta_t_s']:.3f}",f"{r['speed_kmh']:.2f}"])
        table(["Reading","Run ID","Direction","Class","Zone","Marks / GPS","Metres","Seconds","km/h"],
              logs, [10,13,12,10,12,16,9,10,8],size=8.2,pad=5)
        subhead("Observation notes")
        notes = [[r.get("record_id") or "—",r.get("timestamp_iso") or "—",r.get("light_weather") or "—",
                  r.get("vantage") or "—","   /   ".join(str(r[k]) for k in ("video_or_photo_ref","notes") if r.get(k)) or "—"]
                 for _,r in data.iterrows()]
        table(["Reading","Time recorded","Conditions","Observer position","Reference / notes"],notes,[11,24,15,20,30],size=8.3)

    heading("C", "National context", "Ministry of Road Transport and Highways   /   Road Accidents in India. These national figures are separate from the recorded corridor observations.")
    if morth_2023_2024_df is not None and not morth_2023_2024_df.empty:
        flags, records = {}, []
        for _,r in morth_2023_2024_df.iterrows():
            unit = str(r["unit"])
            decimals = 1 if "percent" in unit or "deaths/100" in unit else 0
            flag = flags.setdefault(str(r["verification_status"]),chr(65+len(flags)))
            records.append([r["metric"],unit,number(r["value_2023"],decimals),number(r["value_2024"],decimals),flag])
        table(["Measure","Unit","2023","2024","Key"],records,[47,17,14,14,8],size=9.1,pad=5)
        subhead("Source verification key")
        for flag, key in flags.items():
            if flag.startswith("DERIVED"):
                desc = "Calculated from published figures"
            elif "SECONDARY" in flag:
                desc = "Secondary source. Check the ministry PDF."
            else:
                desc = "Cross-checked. Confirm the exact table number."
            story.append(_p(f"{key}     {desc}",style(9,SLATE,True,1)))
            story.append(_p(flag,style(7.5,SLATE,False,5)))
        story.append(_p("Cross-check items marked for verification against the original ministry tables before citation. Derived percentages are calculated from the source counts.",small))
    elif morth_df is not None and not morth_df.empty:
        table(["Measure","Value","Unit","Year","Reference"],
              [[r.get(k,"") for k in ("metric","value","unit","year","table_ref")] for _,r in morth_df.iterrows()],
              [40,16,12,10,22])
    else:
        story.append(_p("National reference data unavailable.",small))

    heading("D", "References", "Standards, research and source publications used by the assessment tool. Confirm applicable editions and amendments with the road authority.")
    for name,ref in CITATION_LIST:
        if name.startswith("CPWD"):
            ref = "Central Public Works Department. Delhi Schedule of Rates, Civil 2023 Vol. II and E&M 2025. Item-level PDF links are available under Sources in Speedwise."
        elif name.startswith("MoRTH"):
            ref = "Ministry of Road Transport and Highways, Government of India. Road Accidents in India, 2023 and 2024. See Annex C for the verification status of each figure."
        elif name.startswith("Open-Source"):
            ref = "Python, FastAPI, Pandas and NumPy for the survey engine. ReportLab and Pillow for document production."
        story.append(_p(name,style(9.8,blue,True,2,True)))
        story.append(_p(ref,style(8.9,space=7)))
    doc.build(story, onFirstPage=cover, onLaterPages=running)
    return buf.getvalue()
