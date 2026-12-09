from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
import zipfile

from cp_log.bridge import execute
from cp_log.excel import NS, OUTPUT_NAME, excel_date, export_pending, refresh_export, workbook_bytes
from cp_log.presentation import display_rows
from cp_log.store import Store
from test_store import submission


class ExcelTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cp-log-excel-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.code = self.root / "C++ solution #1.cpp"
        self.code.write_text("int main() {}", encoding="utf-8")
        self.store = Store(self.root / "data/log.sqlite", self.root)
        self.store.record_submissions([submission()], code_links={1: self.code})

    def workbook(self):
        return zipfile.ZipFile(io.BytesIO(workbook_bytes(display_rows(self.store))))

    def test_typed_values_freeze_filters_and_safe_links(self):
        with self.workbook() as archive:
            self.assertIsNone(archive.testzip())
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            cells = {cell.attrib["r"]: cell for cell in sheet.findall(f".//{{{NS}}}c")}
            self.assertNotIn("t", cells["A5"].attrib)
            self.assertAlmostEqual(float(cells["A5"].find(f"{{{NS}}}v").text),
                (datetime.fromtimestamp(1700000000)-datetime(1899,12,30)).total_seconds()/86400)
            self.assertEqual(cells["C5"].find(f".//{{{NS}}}t").text, "Codeforces")
            self.assertEqual(cells["D5"].find(f"{{{NS}}}v").text, "800")
            self.assertEqual(cells["F5"].find(f"{{{NS}}}v").text, "1")
            self.assertEqual(sheet.find(f".//{{{NS}}}pane").attrib["ySplit"], "4")
            table = ET.fromstring(archive.read("xl/tables/table1.xml"))
            self.assertEqual(table.find(f"{{{NS}}}autoFilter").attrib["ref"], "A4:J5")
            links = archive.read("xl/worksheets/_rels/sheet1.xml.rels").decode()
            self.assertIn("https://codeforces.com/problemset/problem/1903/A", links)
            self.assertIn("vscode://file/", links)
            self.assertIn("%231.cpp", links)
            self.assertNotIn("Time Taken", archive.read("xl/worksheets/sheet1.xml").decode())

    def test_codechef_platform_and_local_code_link_export_to_correct_columns(self):
        self.store.record_manual_codechef(code={"problem_id": "codechef:EXAM_RESULT",
            "url": "https://www.codechef.com/problems/EXAM_RESULT", "name": "Exam Result",
            "code_path": str(self.code)}, verdict="OK", submitted_at=1700000010)
        rows = display_rows(self.store)
        chef = next(row for row in rows if row["platform"] == "codechef")
        with zipfile.ZipFile(io.BytesIO(workbook_bytes(rows))) as archive:
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            cells = {item.attrib["r"]: item for item in sheet.findall(f".//{{{NS}}}c")}
            self.assertEqual(cells["C5"].find(f".//{{{NS}}}t").text, "CodeChef")
            self.assertEqual(cells["J5"].find(f".//{{{NS}}}t").text, self.code.name)
            links = archive.read("xl/worksheets/_rels/sheet1.xml.rels").decode()
            self.assertIn("https://www.codechef.com/problems/EXAM_RESULT", links)
            self.assertIn("vscode://file/", links)

    def test_manual_text_is_literal_unicode_and_blank_reviews_stay_blank(self):
        insight = '=HYPERLINK("https://invalid.test","text")\n保留 < & _x000A_\x01'
        self.store.save_review("codeforces:1903:A", key_insight=insight)
        with self.workbook() as archive:
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            self.assertFalse(sheet.findall(f".//{{{NS}}}f"))
            cells = {cell.attrib["r"]: cell for cell in sheet.findall(f".//{{{NS}}}c")}
            self.assertEqual(cells["I5"].attrib["t"], "inlineStr")
            self.assertIn("保留 < &", cells["I5"].find(f".//{{{NS}}}t").text)
            self.assertIn("_x005F_x000A_", cells["I5"].find(f".//{{{NS}}}t").text)
            self.assertIn("_x0001_", cells["I5"].find(f".//{{{NS}}}t").text)
            self.assertIsNone(cells["G5"].find(f".//{{{NS}}}t"))

    def test_locked_workbook_never_loses_saved_review_or_destroys_previous_snapshot(self):
        self.assertFalse(refresh_export(self.store)["export_pending"])
        output = self.store.database.parent / OUTPUT_NAME
        previous = output.read_bytes()
        with patch("cp_log.excel.os.replace", side_effect=PermissionError("Workbook open in Excel")):
            result = execute({"action": "review", "problem_id": "codeforces:1903:A",
                              "fields": {"key_insight": "Saved while Excel is open"}}, self.root, output.parent)
        self.assertTrue(result["export_pending"])
        self.assertEqual(output.read_bytes(), previous)
        self.assertEqual(self.store.problems()[0]["key_insight"], "Saved while Excel is open")
        self.assertFalse(list(output.parent.glob(".cp-log-export-*.tmp")))
        self.assertFalse(refresh_export(self.store, force=True)["export_pending"])
        self.assertFalse(export_pending(self.store))
        self.assertNotEqual(previous, output.read_bytes())

    def test_missing_or_outside_code_never_produces_an_external_file_link(self):
        self.code.unlink()
        row, = display_rows(self.store)
        self.assertIsNone(row["code_uri"])
        self.assertNotIn("code_path", row)
        with self.store.connection() as db:
            db.execute("UPDATE problems SET code_path=?, url=?", (str(self.root.parent), "javascript:alert(1)"))
        row, = display_rows(self.store)
        self.assertIsNone(row["code_uri"])
        self.assertIsNone(row["url"])

    def test_empty_workbook_and_date_only_values_remain_usable(self):
        with zipfile.ZipFile(io.BytesIO(workbook_bytes([]))) as archive:
            self.assertIsNone(archive.testzip())
            table = ET.fromstring(archive.read("xl/tables/table1.xml"))
            self.assertEqual(table.attrib["ref"], "A4:J5")
        value, style = excel_date({"last_submitted": None, "imported_date": "2026-12-04"})
        self.assertEqual(style, 8)
        self.assertEqual(value, int(value))

    def test_old_synced_code_links_use_exact_metadata_and_never_guess_between_languages(self):
        directory = self.root / ".cph"
        directory.mkdir()
        with self.store.connection() as db:
            db.execute("UPDATE problems SET code_path=NULL")
        metadata = {"srcPath": str(self.code), "url": "https://codeforces.com/contest/1903/problem/A"}
        (directory / "any.prob").write_text(json.dumps(metadata), encoding="utf-8")
        before = self.store.database.read_bytes()
        self.assertIsNotNone(display_rows(self.store)[0]["code_uri"])
        self.assertEqual(before, self.store.database.read_bytes())
        other = self.root / "other.py"
        other.write_text("pass", encoding="utf-8")
        (directory / "second.prob").write_text(json.dumps({**metadata, "srcPath": str(other)}), encoding="utf-8")
        self.assertIsNone(display_rows(self.store)[0]["code_uri"])
        with self.store.connection() as db:
            db.execute("UPDATE problems SET code_path=?", (str(self.code),))
        self.assertEqual(display_rows(self.store)[0]["code_name"], self.code.name)

    def test_oversized_insight_is_reported_without_truncating_or_modifying_log(self):
        self.store.save_review("codeforces:1903:A", key_insight="x" * 32768)
        before = hashlib.sha256(self.store.database.read_bytes()).hexdigest()
        result = refresh_export(self.store)
        self.assertTrue(result["export_pending"])
        self.assertIn("32,767", result["export_error"])
        self.assertEqual(hashlib.sha256(self.store.database.read_bytes()).hexdigest(), before)
        self.assertEqual(len(self.store.problems()[0]["key_insight"]), 32768)

    def test_wrapped_tags_are_not_clipped_when_insight_is_empty(self):
        raw = submission()
        raw["problem"]["tags"] = ["constructive algorithms", "data structures", "divide and conquer", "greedy", "math", "sortings"]
        self.store.record_submissions([raw])
        with self.workbook() as archive:
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            row = sheet.find(f".//{{{NS}}}row[@r='5']")
            self.assertGreater(float(row.attrib["ht"]), 36)
