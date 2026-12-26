"""Zero-dependency OOXML (.xlsx) workbook writer and reader using Python stdlib."""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

_INVALID_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")
_FORMULA_PREFIXES = ("=", "+", "@", "\t", "\r")
_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _col_letter(idx_zero: int) -> str:
    n = idx_zero + 1
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _safe_sheet_name(raw: str, used: set[str]) -> str:
    cleaned = _INVALID_SHEET_CHARS.sub(" ", str(raw or "Sheet")).strip().strip("'") or "Sheet"
    base = cleaned[:31]
    name = base
    n = 2
    while name.lower() in used:
        suffix = f" ({n})"
        name = base[: 31 - len(suffix)] + suffix
        n += 1
    used.add(name.lower())
    return name


def _xml_text(val: Any) -> str:
    if val is None:
        return ""
    s = str(val)
    # Strip illegal XML 1.0 control characters.
    s = "".join(ch for ch in s if ch in ("\n", "\r", "\t") or ord(ch) >= 0x20)
    # Defuse spreadsheet formula injection on string cells.
    if s and (s[0] in _FORMULA_PREFIXES or (s[0] == "-" and not _is_numeric_str(s))):
        s = "'" + s
    return escape(s)


def _is_numeric_str(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def _to_number(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        import math

        return float(val) if math.isfinite(float(val)) else None
    s = str(val).strip()
    if not s:
        return None
    try:
        import math

        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


# Style indices mapped in _styles_xml():
# 0: default text (left, wrap off)
# 1: header (bold white on #12161C, thin border, wrap on)
# 2: text normal (border)
# 3: text zebra (fill #F3F4F6, border)
# 4: int normal (#,##0)
# 5: int zebra
# 6: dec2 normal (#,##0.00)
# 7: dec2 zebra
# 8: inr normal (₹#,##0.00)
# 9: inr zebra
# 10: dec1 normal (#,##0.0)
# 11: dec1 zebra
# 12: section / bold label (border)
_FMT_STYLE = {
    "text": (2, 3),
    "int": (4, 5),
    "dec2": (6, 7),
    "inr": (8, 9),
    "dec1": (10, 11),
}


def _styles_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <numFmts count="4">
    <numFmt numFmtId="164" formatCode="#,##0"/>
    <numFmt numFmtId="165" formatCode="#,##0.00"/>
    <numFmt numFmtId="166" formatCode="₹#,##0.00"/>
    <numFmt numFmtId="167" formatCode="#,##0.0"/>
  </numFmts>
  <fonts count="3">
    <font><sz val="10"/><name val="Segoe UI"/><color rgb="FF12161C"/></font>
    <font><b/><sz val="10"/><name val="Segoe UI"/><color rgb="FFFFFFFF"/></font>
    <font><b/><sz val="10"/><name val="Segoe UI"/><color rgb="FF12161C"/></font>
  </fonts>
  <fills count="4">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF12161C"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFF3F4F6"/></patternFill></fill>
  </fills>
  <borders count="2">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFD1D5DB"/></left>
      <right style="thin"><color rgb="FFD1D5DB"/></right>
      <top style="thin"><color rgb="FFD1D5DB"/></top>
      <bottom style="thin"><color rgb="FFD1D5DB"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>
  </cellStyleXfs>
  <cellXfs count="13">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
    <xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="164" fontId="0" fillId="3" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="165" fontId="0" fillId="3" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="166" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="166" fontId="0" fillId="3" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="167" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="167" fontId="0" fillId="3" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
  </cellXfs>
  <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def _sheet_xml(headers: list[str], rows: list[list[Any]], formats: list[str] | None = None, bold_rows: set[int] | None = None) -> str:
    ncols = max(1, len(headers))
    fmts = list(formats or ["text"] * len(headers))
    while len(fmts) < len(headers):
        fmts.append("text")

    # Estimate column widths cleanly
    widths = [max(10, len(str(h)) + 4) for h in headers]
    for r in rows[:250]:
        for c, val in enumerate(r[: len(headers)]):
            if val is None:
                continue
            line_max = max((len(p) for p in str(val).splitlines()), default=0)
            widths[c] = min(54, max(widths[c], line_max + 3))
    cols_xml = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{widths[i]}" customWidth="1"/>'
        for i in range(len(headers))
    )

    last_col = _col_letter(ncols - 1)
    last_row = 1 + len(rows)
    dim = f"A1:{last_col}{last_row}"

    sheet_rows: list[str] = []
    hdr_cells = "".join(
        f'<c r="{_col_letter(c)}1" s="1" t="inlineStr"><is><t xml:space="preserve">{_xml_text(h)}</t></is></c>'
        for c, h in enumerate(headers)
    )
    sheet_rows.append(f'<row r="1" ht="24" customHeight="1">{hdr_cells}</row>')

    bold_set = bold_rows or set()
    for ri, row in enumerate(rows):
        excel_r = ri + 2
        is_zebra = ri % 2 == 1
        is_bold = ri in bold_set
        cells: list[str] = []
        for c in range(len(headers)):
            val = row[c] if c < len(row) else None
            fmt = fmts[c]
            ref = f"{_col_letter(c)}{excel_r}"
            if val is None or (isinstance(val, str) and val == ""):
                style_idx = 12 if is_bold else (_FMT_STYLE["text"][1] if is_zebra else _FMT_STYLE["text"][0])
                cells.append(f'<c r="{ref}" s="{style_idx}"/>')
                continue
            if fmt != "text" and not isinstance(val, bool):
                num = _to_number(val)
                if num is not None:
                    style_idx = _FMT_STYLE.get(fmt, _FMT_STYLE["dec2"])[1 if is_zebra else 0]
                    num_str = str(int(round(num))) if fmt == "int" else repr(num)
                    cells.append(f'<c r="{ref}" s="{style_idx}"><v>{num_str}</v></c>')
                    continue
            if isinstance(val, bool):
                val = "Yes" if val else "No"
            style_idx = 12 if is_bold else (_FMT_STYLE["text"][1] if is_zebra else _FMT_STYLE["text"][0])
            cells.append(
                f'<c r="{ref}" s="{style_idx}" t="inlineStr"><is><t xml:space="preserve">{_xml_text(val)}</t></is></c>'
            )
        sheet_rows.append(f'<row r="{excel_r}">{"".join(cells)}</row>')

    autofilter = f'<autoFilter ref="A1:{last_col}{max(1, last_row)}"/>' if headers else ""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{_NS_MAIN}">'
        f'<dimension ref="{dim}"/>'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        "</sheetView></sheetViews>"
        '<sheetFormatPr defaultRowHeight="18"/>'
        f"<cols>{cols_xml}</cols>"
        f'<sheetData>{"".join(sheet_rows)}</sheetData>'
        f"{autofilter}"
        "</worksheet>"
    )


def build_xlsx(sheets: list[dict[str, Any]]) -> bytes:
    """Build a multi-sheet OOXML .xlsx workbook in memory."""
    if not sheets:
        raise ValueError("At least one worksheet is required.")
    used: set[str] = set()
    clean_sheets = []
    for sh in sheets:
        clean_sheets.append(
            {
                "name": _safe_sheet_name(sh.get("name", "Sheet"), used),
                "headers": [str(h) for h in sh.get("headers", [])],
                "rows": sh.get("rows", []),
                "formats": sh.get("formats"),
                "bold_rows": set(sh.get("bold_rows") or ()),
            }
        )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        overrides = "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(clean_sheets) + 1)
        )
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f"{overrides}</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>',
        )
        wb_sheets = "".join(
            f'<sheet name="{escape(sh["name"])}" sheetId="{i}" r:id="rId{i}"/>'
            for i, sh in enumerate(clean_sheets, 1)
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{wb_sheets}</sheets></workbook>",
        )
        wb_rels = "".join(
            f'<Relationship Id="rId{i}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(clean_sheets) + 1)
        )
        style_rid = len(clean_sheets) + 1
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{wb_rels}"
            f'<Relationship Id="rId{style_rid}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/></Relationships>',
        )
        zf.writestr("xl/styles.xml", _styles_xml())
        for i, sh in enumerate(clean_sheets, 1):
            zf.writestr(
                f"xl/worksheets/sheet{i}.xml",
                _sheet_xml(sh["headers"], sh["rows"], sh["formats"], sh["bold_rows"]),
            )
    return buf.getvalue()


def _col_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - 64)
    return max(0, idx - 1)


def read_xlsx_rows(raw: bytes) -> list[dict[str, str]]:
    """Read the first worksheet of an .xlsx file into a list of string dicts."""
    ns = {"m": _NS_MAIN}
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        names = set(zf.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS_MAIN}}}t")))

        sheet_name = "xl/worksheets/sheet1.xml"
        if sheet_name not in names:
            candidates = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not candidates:
                raise ValueError("No worksheet found inside Excel file.")
            sheet_name = candidates[0]

        root = ET.fromstring(zf.read(sheet_name))
        parsed_rows: list[list[str]] = []
        for row_el in root.findall(".//m:sheetData/m:row", ns):
            values: dict[int, str] = {}
            max_c = -1
            for c_el in row_el.findall("m:c", ns):
                ref = c_el.get("r", "")
                ci = _col_index(ref) if ref else (max_c + 1)
                max_c = max(max_c, ci)
                ctype = c_el.get("t", "")
                if ctype == "s":
                    v_el = c_el.find("m:v", ns)
                    idx = int(v_el.text) if v_el is not None and v_el.text is not None else -1
                    values[ci] = shared[idx] if 0 <= idx < len(shared) else ""
                elif ctype == "inlineStr":
                    values[ci] = "".join(t.text or "" for t in c_el.iter(f"{{{_NS_MAIN}}}t"))
                elif ctype == "b":
                    v_el = c_el.find("m:v", ns)
                    values[ci] = "TRUE" if (v_el is not None and v_el.text == "1") else "FALSE"
                else:
                    v_el = c_el.find("m:v", ns)
                    values[ci] = (v_el.text or "") if v_el is not None else ""
            if max_c >= 0:
                parsed_rows.append([values.get(i, "") for i in range(max_c + 1)])

    if not parsed_rows:
        return []
    headers = [h.strip() for h in parsed_rows[0]]
    out: list[dict[str, str]] = []
    for row in parsed_rows[1:]:
        if not any(str(v).strip() for v in row):
            continue
        out.append({headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers)) if headers[i]})
    return out
