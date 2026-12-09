"""Small, dependency-free XLSX snapshots. The database remains authoritative."""

from datetime import date, datetime
import io
import os
from pathlib import Path
import re
import tempfile
import textwrap
from xml.etree import ElementTree as ET
import zipfile

from .presentation import display_rows


NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
ET.register_namespace("", NS)
ET.register_namespace("r", REL)
HEADERS = ("Last submitted", "Problem", "Platform", "Rating", "Tags", "Submissions", "Outcome",
           "Failure Mode", "Key Insight", "Code")
OUTPUT_NAME = "Problem Log.xlsx"


def node(parent, name, attributes=None, text=None):
    child = ET.SubElement(parent, "{" + NS + "}" + name, attributes or {})
    child.text = text
    return child


def xml(element):
    return ET.tostring(element, encoding="utf-8", xml_declaration=True)


def safe_text(value):
    value = str(value)
    if len(value.encode("utf-16-le")) // 2 > 32767:
        raise ValueError("A log field exceeds Excel's 32,767-character cell limit. The saved log is unchanged.")
    # OOXML escapes XML control characters and protects literal escape sequences.
    value = re.sub(r"_x[0-9A-Fa-f]{4}_", lambda match: "_x005F_" + match[0][1:], value)
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", lambda match: f"_x{ord(match[0]):04X}_", value)


def cell(row, ref, value, style=4):
    item = node(row, "c", {"r": ref, "s": str(style)})
    if value is None or value == "":
        return
    if isinstance(value, (int, float)):
        node(item, "v", text=str(value))
    else:
        item.set("t", "inlineStr")
        text = node(node(item, "is"), "t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
        text.text = safe_text(value)  # Always text, including values starting with =, +, - or @.


def excel_date(row):
    if row["last_submitted"] is not None:
        local = datetime.fromtimestamp(row["last_submitted"])
        return (local - datetime(1899, 12, 30)).total_seconds() / 86400, 7
    if row.get("imported_date"):
        return (date.fromisoformat(row["imported_date"]) - date(1899, 12, 30)).days, 8
    return None, 7


def wrapped_lines(value, width):
    if not isinstance(value, str):
        return 1
    return sum(max(1, len(textwrap.wrap(line, width=max(8, int(width * .85)))))
               for line in value.split("\n"))


STYLES = f'''<?xml version="1.0" encoding="UTF-8"?>
<styleSheet xmlns="{NS}">
<numFmts count="2"><numFmt numFmtId="164" formatCode="dd mmm yyyy hh:mm"/>
<numFmt numFmtId="165" formatCode="dd mmm yyyy"/></numFmts>
<fonts count="5">
<font><sz val="11"/><color rgb="FF23334A"/><name val="Aptos"/></font>
<font><b/><sz val="20"/><color rgb="FF183450"/><name val="Aptos"/></font>
<font><sz val="11"/><color rgb="FF586A82"/><name val="Aptos"/></font>
<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Aptos"/></font>
<font><u/><sz val="11"/><color rgb="FF2059C9"/><name val="Aptos"/></font>
</fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF183450"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="10">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center"/></xf>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="3" fillId="2" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1" applyNumberFormat="1"><alignment horizontal="center" vertical="top"/></xf>
<xf numFmtId="1" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1" applyNumberFormat="1"><alignment horizontal="center" vertical="top"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"><alignment vertical="top"/></xf>
<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="4" fillId="0" borderId="0" xfId="0"><alignment vertical="top" wrapText="1"/></xf>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
<dxfs count="0"/><tableStyles count="0" defaultTableStyle="TableStyleMedium2" defaultPivotStyle="PivotStyleLight16"/>
</styleSheet>'''


def workbook_bytes(rows):
    if len(rows) > 1_048_572:
        raise ValueError("The log exceeds Excel's worksheet row limit")
    sheet = ET.Element("{" + NS + "}worksheet")
    last_row = max(5, len(rows) + 4)
    node(sheet, "dimension", {"ref": f"A1:J{last_row}"})
    view = node(node(sheet, "sheetViews"), "sheetView", {"workbookViewId": "0", "showGridLines": "0"})
    node(view, "pane", {"ySplit": "4", "topLeftCell": "A5", "activePane": "bottomLeft", "state": "frozen"})
    node(sheet, "sheetFormatPr", {"defaultRowHeight": "20"})
    columns = node(sheet, "cols")
    for index, width in enumerate((23, 34, 14, 11, 30, 15, 24, 23, 62, 36), 1):
        node(columns, "col", {"min": str(index), "max": str(index), "width": str(width), "customWidth": "1"})
    data = node(sheet, "sheetData")
    title = node(data, "row", {"r": "1", "ht": "38", "customHeight": "1"})
    for letter in "ABCDEFGHIJ":
        cell(title, letter + "1", "Problem Log" if letter == "A" else None, 1)
    subtitle = node(data, "row", {"r": "2", "ht": "24", "customHeight": "1"})
    cell(subtitle, "A2", "Saved snapshot. Edit reviews in VS Code. Counts include recorded submissions; times use this computer's local timezone.", 2)
    header = node(data, "row", {"r": "4", "ht": "27", "customHeight": "1"})
    for letter, text in zip("ABCDEFGHIJ", HEADERS):
        cell(header, letter + "4", text, 3)
    links = []
    for number, record in enumerate(rows, 5):
        row = node(data, "row", {"r": str(number), "ht": "36", "customHeight": "1"})
        submitted, date_style = excel_date(record)
        values = (submitted, record["name"], "CodeChef" if record["platform"] == "codechef" else "Codeforces",
                  record["rating"], ", ".join(record["tags"]), record["submission_count"],
                  record["outcome"], record["failure_mode"], record["key_insight"],
                  record.get("code_name") or "Unavailable")
        styles = (date_style, 9 if record.get("url") else 4, 4, 6, 4, 5, 4, 4, 4,
                  9 if record.get("code_uri") else 4)
        # Tags and long names can require more space than an empty insight.
        # Fit every wrapped text column instead of clipping those rows.
        lines = max(wrapped_lines(value, width)
                    for value, width in zip(values, (23, 34, 14, 11, 30, 15, 24, 23, 62, 36)))
        row.set("ht", str(min(409, max(36, lines * 16 + 8))))
        for letter, value, style in zip("ABCDEFGHIJ", values, styles):
            cell(row, letter + str(number), value, style)
        for letter, target in (("B", record.get("url")), ("J", record.get("code_uri"))):
            if target:
                links.append((f"{letter}{number}", target))
    merged = node(sheet, "mergeCells", {"count": "2"})
    node(merged, "mergeCell", {"ref": "A1:J1"})
    node(merged, "mergeCell", {"ref": "A2:J2"})
    relations = ET.Element("{" + PKG + "}Relationships")
    ET.SubElement(relations, "{" + PKG + "}Relationship", {"Id": "table", "Type": REL + "/table", "Target": "../tables/table1.xml"})
    if links:
        hyperlinks = node(sheet, "hyperlinks")
        for index, (ref, target) in enumerate(links):
            identity = f"link{index}"
            node(hyperlinks, "hyperlink", {"ref": ref, "{" + REL + "}id": identity})
            ET.SubElement(relations, "{" + PKG + "}Relationship", {"Id": identity, "Type": REL + "/hyperlink", "Target": target, "TargetMode": "External"})
    node(sheet, "pageMargins", {"left": "0.25", "right": "0.25", "top": "0.5", "bottom": "0.5", "header": "0.2", "footer": "0.2"})
    node(sheet, "pageSetup", {"orientation": "landscape", "fitToWidth": "1", "fitToHeight": "0"})
    node(node(sheet, "tableParts", {"count": "1"}), "tablePart", {"{" + REL + "}id": "table"})
    table = ET.Element("{" + NS + "}table", {"id": "1", "name": "ProblemLog", "displayName": "ProblemLog",
                                                "ref": f"A4:J{last_row}", "totalsRowShown": "0"})
    node(table, "autoFilter", {"ref": f"A4:J{last_row}"})
    table_columns = node(table, "tableColumns", {"count": "10"})
    for number, name in enumerate(HEADERS, 1):
        node(table_columns, "tableColumn", {"id": str(number), "name": name})
    node(table, "tableStyleInfo", {"name": "TableStyleMedium2", "showFirstColumn": "0", "showLastColumn": "0", "showRowStripes": "1", "showColumnStripes": "0"})
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '''<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/><Override PartName="/xl/tables/table1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml"/></Types>''')
        archive.writestr("_rels/.rels", f'<Relationships xmlns="{PKG}"><Relationship Id="workbook" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{NS}" xmlns:r="{REL}"><bookViews><workbookView/></bookViews><sheets><sheet name="Problem Log" sheetId="1" r:id="sheet"/></sheets></workbook>')
        archive.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{PKG}"><Relationship Id="sheet" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="styles" Type="{REL}/styles" Target="styles.xml"/></Relationships>')
        archive.writestr("xl/styles.xml", STYLES)
        archive.writestr("xl/worksheets/sheet1.xml", xml(sheet))
        archive.writestr("xl/worksheets/_rels/sheet1.xml.rels", xml(relations))
        archive.writestr("xl/tables/table1.xml", xml(table))
    return output.getvalue()


def export_pending(store):
    target = store.database.parent / OUTPUT_NAME
    return not target.exists() or store.database.stat().st_mtime_ns > target.stat().st_mtime_ns


def refresh_export(store, *, force=False):
    target = store.database.parent / OUTPUT_NAME
    temporary = None
    try:
        if force or export_pending(store):
            snapshot_time = store.database.stat().st_mtime_ns
            content = workbook_bytes(display_rows(store))
            with tempfile.NamedTemporaryFile(prefix=".cp-log-export-", suffix=".tmp", dir=target.parent, delete=False) as output:
                temporary = Path(output.name)
                output.write(content)
            os.replace(temporary, target)  # Excel locks leave the old snapshot intact.
            # A concurrent log update must not be hidden by a newer file-write time.
            os.utime(target, ns=(snapshot_time, snapshot_time))
            if export_pending(store):
                return {"export_pending": True, "export_error": "Log saved. It changed during export; export again to refresh the snapshot."}
        return {"export_pending": False, "export_path": str(target)}
    except (OSError, ValueError) as error:
        if isinstance(error, PermissionError):
            message = "Log saved. Close Problem Log.xlsx in Excel, then export again."
        elif isinstance(error, ValueError):
            message = f"Log saved. Excel export is pending: {error}"
        else:
            message = "Log saved. The Excel snapshot could not be written. Check the export folder and try again."
        return {"export_pending": True, "export_error": message}
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
