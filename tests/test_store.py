from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cp_log.store import Store


def submission(identifier=1, *, number=1903, index="A", timestamp=1700000000, verdict="OK"):
    return {
        "id": identifier, "creationTimeSeconds": timestamp, "verdict": verdict,
        "problem": {"contestId": number, "index": index, "name": "Halloumi Boxes",
                    "rating": 800, "tags": ["sortings"]},
    }


class LogIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cp-log-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.code = self.workspace / "solution.py"
        self.code.write_text("print('solution')\n", encoding="utf-8")
        self.store = Store(self.root / "data" / "log.sqlite", self.workspace)

    def test_retries_do_not_inflate_counts_or_overwrite_review(self):
        self.assertEqual(self.store.record_submissions([submission()], code_links={1: self.code}), 1)
        self.store.save_review("codeforces:1903:A", outcome="Solved-after-hint",
                               failure_mode="missed-insight", key_insight="Compare adjacent values → sorted?")
        self.assertEqual(self.store.record_submissions([submission(), submission()]), 0)
        row, = self.store.problems()
        self.assertEqual(row["submission_count"], 1)
        self.assertEqual(row["platform"], "codeforces")
        self.assertEqual(row["outcome"], "Solved-after-hint")
        self.assertEqual(row["key_insight"], "Compare adjacent values → sorted?")
        self.assertEqual(self.store.linked_code(row["problem_id"]), str(self.code.resolve()))

    def test_new_attempt_updates_count_and_order_without_a_new_problem(self):
        self.store.record_submissions([submission(1), submission(2, number=1904)])
        self.store.record_submissions([submission(3, timestamp=1700000020, verdict="WRONG_ANSWER")])
        rows = self.store.problems()
        self.assertEqual(rows[0]["problem_id"], "codeforces:1903:A")
        self.assertEqual(rows[0]["submission_count"], 2)
        self.assertEqual(rows[0]["last_submission_id"], 3)
        self.assertEqual(self.store.stats(), {"problems": 2, "accepted_problems": 2, "recorded_submissions": 3})
        self.assertEqual(rows[0]["outcome"], "")  # Acceptance cannot infer assistance.

    def test_pending_verdict_refresh_and_rejudge(self):
        self.store.record_submissions([submission(verdict=None)])
        self.assertEqual(self.store.stats()["accepted_problems"], 0)
        self.store.record_submissions([submission(verdict="OK")])
        self.store.record_submissions([submission(verdict=None)])
        self.assertTrue(self.store.problems()[0]["accepted"])
        self.store.record_submissions([submission(verdict="WRONG_ANSWER")])
        self.assertEqual(self.store.stats()["accepted_problems"], 0)
        self.assertEqual(self.store.stats()["recorded_submissions"], 1)

    def test_invalid_batch_rolls_back_all_changes(self):
        self.store.record_submissions([submission()])
        collision = submission(1, number=1999)
        with self.assertRaises(ValueError):
            self.store.record_submissions([submission(2, timestamp=1699999999), collision])
        self.assertEqual(self.store.stats()["recorded_submissions"], 1)
        self.assertEqual(len(self.store.problems()), 1)
        malformed = submission(3)
        malformed["creationTimeSeconds"] = True
        with self.assertRaises(ValueError):
            self.store.record_submissions([submission(2), malformed])
        self.assertEqual(self.store.stats()["recorded_submissions"], 1)

    def test_unrated_and_unavailable_metadata_are_not_invented(self):
        raw = submission()
        del raw["problem"]["rating"]
        raw["problem"]["tags"] = []
        self.store.record_submissions([raw])
        row, = self.store.problems()
        self.assertIsNone(row["rating"])
        self.assertEqual(row["tags"], [])
        self.assertIsNone(row["code_path"])

    def test_problemset_metadata_fills_only_missing_fields_of_matching_codeforces_problem(self):
        raw = submission()
        raw["problem"].pop("rating")
        raw["problem"]["tags"] = ["math"]
        self.store.record_submissions([raw])
        updates = self.store.update_problem_metadata([
            {"contestId": 1903, "index": "A", "rating": 1200, "tags": ["math", "greedy"]},
            {"contestId": 1904, "index": "A", "rating": 800, "tags": ["dp"]},
        ])
        row, = self.store.problems()
        self.assertEqual(updates, 1)
        self.assertEqual((row["rating"], row["tags"]), (1200, ["math", "greedy"]))

    def test_old_attempt_cannot_replace_newer_file_or_metadata(self):
        other_code = self.workspace / "older.py"
        other_code.write_text("pass\n", encoding="utf-8")
        self.store.record_submissions([submission(2, timestamp=1700000010)], code_links={2: self.code})
        old = submission(1)
        old["problem"]["name"] = "Old name"
        self.store.record_submissions([old], code_links={1: other_code})
        row, = self.store.problems()
        self.assertEqual(row["name"], "Halloumi Boxes")
        self.assertEqual(row["code_path"], str(self.code))

    def test_file_links_require_exact_submission_and_existing_workspace_file(self):
        outside = self.root / "outside.py"
        outside.write_text("pass", encoding="utf-8")
        for links in ({99: self.code}, {1: outside}, {1: self.workspace}):
            with self.subTest(links=links), self.assertRaises(ValueError):
                self.store.record_submissions([submission()], code_links=links)
        self.assertEqual(self.store.stats()["recorded_submissions"], 0)
        self.store.record_submissions([submission()], code_links={1: self.code})
        self.code.unlink()
        with self.assertRaises(FileNotFoundError):
            self.store.linked_code("codeforces:1903:A")

    def test_review_is_validated_and_persists_after_reopening(self):
        self.store.record_submissions([submission()])
        with self.assertRaises(ValueError):
            self.store.save_review("codeforces:1903:A", outcome="AC", failure_mode="", key_insight="")
        with self.assertRaises(ValueError):
            self.store.save_review("codeforces:1903:A", outcome="", failure_mode="new-category", key_insight="")
        with self.assertRaises(KeyError):
            self.store.save_review("missing", outcome="", failure_mode="", key_insight="")
        self.store.save_review("codeforces:1903:A", outcome="Unsolved", failure_mode="", key_insight="  Keep wording.\n")
        reopened = Store(self.store.database, self.workspace)
        self.assertEqual(reopened.problems()[0]["key_insight"], "  Keep wording.\n")

    def test_blank_partial_postponed_and_cleared_reviews_for_both_languages(self):
        for extension in (".py", ".cpp"):
            with self.subTest(extension=extension):
                code = self.workspace / ("solution" + extension)
                code.write_text("// or # solution\n", encoding="utf-8")
                identifier = 1 if extension == ".py" else 2
                number = 1903 + identifier
                key = f"codeforces:{number}:A"
                self.store.record_submissions([submission(identifier, number=number)], code_links={identifier: code})
                row = next(row for row in self.store.problems() if row["problem_id"] == key)
                self.assertEqual((row["outcome"], row["failure_mode"], row["key_insight"]), ("", "", ""))
                self.store.save_review(key, key_insight="Filled in later")
                reopened = Store(self.store.database, self.workspace)
                reopened.save_review(key, outcome="Solved-unaided")
                self.store.record_submissions([submission(identifier + 10, number=number, timestamp=1700000001)])
                row = next(row for row in self.store.problems() if row["problem_id"] == key)
                self.assertEqual(row["key_insight"], "Filled in later")
                self.assertEqual(row["outcome"], "Solved-unaided")
                self.assertEqual(row["failure_mode"], "")
                reopened.save_review(key, outcome="", key_insight="")
                row = next(row for row in self.store.problems() if row["problem_id"] == key)
                self.assertEqual((row["outcome"], row["failure_mode"], row["key_insight"]), ("", "", ""))
                self.assertEqual(row["submission_count"], 2)

    def test_review_cannot_edit_any_automatic_metadata(self):
        self.store.record_submissions([submission()])
        before = self.store.problems()
        for field in ("name", "url", "rating", "tags", "submitted_at", "code_path", "submission_count"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.store.save_review("codeforces:1903:A", **{field: "manual value"})
        self.assertEqual(self.store.problems(), before)

    def test_schema_has_only_the_two_required_tables(self):
        with closing(sqlite3.connect(self.store.database)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(tables, {"problems", "submissions"})

    def test_codechef_manual_receipts_are_platform_aware_and_count_each_confirmed_click(self):
        code = {"problem_id": "codechef:EXAM_RESULT", "url": "https://www.codechef.com/problems/EXAM_RESULT",
                "name": "Exam Result", "code_path": str(self.code)}
        first = self.store.record_manual_codechef(code=code, verdict="WRONG_ANSWER", submitted_at=1700000000)
        second = self.store.record_manual_codechef(code=code, verdict="OK", submitted_at=1700000020)
        row, = self.store.problems()
        self.assertNotEqual(first["submission_id"], second["submission_id"])
        self.assertLess(first["submission_id"], 0)
        self.assertEqual(row["platform"], "codechef")
        self.assertEqual(row["url"], code["url"])
        self.assertEqual(row["submission_count"], 2)
        self.assertEqual(row["last_submitted"], 1700000020)
        self.assertTrue(row["accepted"])

    def test_codechef_receipt_rejects_mismatched_identity_and_outside_code(self):
        code = {"problem_id": "codechef:OTHER", "url": "https://www.codechef.com/problems/EXAM_RESULT",
                "name": "Exam Result", "code_path": str(self.code)}
        with self.assertRaises(ValueError):
            self.store.record_manual_codechef(code=code, verdict="OK", submitted_at=1700000000)
        code["problem_id"] = "codechef:EXAM_RESULT"
        code["code_path"] = str(self.root / "outside.py")
        with self.assertRaises(ValueError):
            self.store.record_manual_codechef(code=code, verdict="OK", submitted_at=1700000000)
        self.assertEqual(self.store.stats()["recorded_submissions"], 0)

    def test_old_schema_migrates_existing_rows_to_codeforces(self):
        database = self.root / "legacy.sqlite"
        with closing(sqlite3.connect(database)) as db:
            db.executescript("""CREATE TABLE problems (problem_id TEXT PRIMARY KEY,url TEXT NOT NULL,name TEXT NOT NULL,
                rating INTEGER,tags TEXT NOT NULL DEFAULT '[]',imported_date TEXT,code_path TEXT,
                outcome TEXT NOT NULL DEFAULT '',failure_mode TEXT NOT NULL DEFAULT '',key_insight TEXT NOT NULL DEFAULT '');
                CREATE TABLE submissions (submission_id INTEGER PRIMARY KEY,problem_id TEXT NOT NULL,
                submitted_at INTEGER NOT NULL,verdict TEXT);
                INSERT INTO problems(problem_id,url,name) VALUES('codeforces:1:A','https://codeforces.com/problemset/problem/1/A','A');""")
        migrated = Store(database, self.workspace)
        self.assertEqual(migrated.problems()[0]["platform"], "codeforces")


if __name__ == "__main__":
    unittest.main()
