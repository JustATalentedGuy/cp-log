from contextlib import contextmanager
import io
import json
from pathlib import Path
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from cp_log.bridge import execute
from cp_log.codeforces import APIError, problemset_page, recent_submissions, submission_page
from cp_log.store import Store
from cp_log.sync import sync_account, watch_submission
from cp_log.sync_state import write_config
from test_store import submission


def raw_record(identifier=1, *, verdict="OK", language="PyPy 3"):
    raw = submission(identifier, verdict=verdict)
    raw["creationTimeSeconds"] += 1
    raw.update(author={"members": [{"handle": "example_user"}]}, programmingLanguage=language)
    return raw


class PublicAPITests(unittest.TestCase):
    def opener(self, payload):
        @contextmanager
        def open_request(request, timeout):
            self.assertEqual(timeout, 10)
            self.assertIn("/api/user.status?handle=example_user&from=1&count=100", request.full_url)
            self.assertNotIn("apiKey", request.full_url)
            self.assertNotIn("includeSources", request.full_url)
            yield io.BytesIO(json.dumps(payload).encode())
        return open_request

    def test_public_metadata_without_credentials_or_source_request(self):
        raw = raw_record()
        self.assertEqual(recent_submissions("example_user", opener=self.opener({"status": "OK", "result": [raw]})), [raw])

    def test_failed_malformed_or_wrong_account_response_is_rejected(self):
        wrong_account = raw_record()
        wrong_account["author"]["members"][0]["handle"] = "someone_else"
        malformed = raw_record()
        malformed["id"] = True
        for response in ({"status": "FAILED", "comment": "Call limit exceeded"},
                         {"status": "OK", "result": [wrong_account]},
                         {"status": "OK", "result": [malformed]}, {"status": "OK", "result": None}):
            with self.subTest(response=response), self.assertRaises(APIError):
                recent_submissions("example_user", opener=self.opener(response))

    def test_offline_error_is_actionable(self):
        def unavailable(*args, **kwargs):
            raise urllib.error.URLError("offline")
        with self.assertRaisesRegex(APIError, "Try Sync later|try Sync later"):
            recent_submissions("example_user", opener=unavailable)

    def test_page_parameters_are_forwarded_and_bounded_without_a_total_history_cap(self):
        @contextmanager
        def open_page(request, timeout):
            self.assertIn('from=1001&count=1000', request.full_url)
            yield io.BytesIO(b'{"status":"OK","result":[]}')
        self.assertEqual(submission_page('example_user', start=1001, count=1000, opener=open_page), [])
        for start,count in ((0,100), (True,100), (1,1001)):
            with self.subTest(start=start,count=count), self.assertRaises(ValueError):
                submission_page('example_user',start=start,count=count,opener=open_page)

    def test_problemset_metadata_request_is_bounded_and_public(self):
        @contextmanager
        def open_page(request, timeout):
            self.assertEqual(timeout, 20)
            self.assertEqual(request.full_url, "https://codeforces.com/api/problemset.problems")
            self.assertNotIn("apiKey", request.full_url)
            yield io.BytesIO(json.dumps({"status": "OK", "result": {"problems": [
                {"contestId": 1903, "index": "A", "rating": 1200, "tags": ["math"]}],
                "problemStatistics": []}}).encode())
        with tempfile.TemporaryDirectory() as directory, patch("cp_log.codeforces.time.sleep"):
            rows = problemset_page(directory, opener=open_page)
        self.assertEqual(rows[0]["rating"], 1200)


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cp-log-sync-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.store = Store(self.root / "log.sqlite", self.root)
        self.clock = 0

    def sleep(self, seconds):
        self.clock += seconds

    def watch(self, code, batches):
        remaining = iter(batches)
        previous = []
        def fetch(handle):
            nonlocal previous
            previous = next(remaining, previous)
            return previous
        events = []
        result = watch_submission(self.store, "example_user", problem_id="codeforces:1903:A",
            code_path=code, started_at=1700000000, fetch=fetch,
            monotonic=lambda: self.clock, sleep=self.sleep, max_seconds=18, emit=events.append)
        return result, events

    def test_delayed_python_and_cpp_capture_with_no_review_input(self):
        for suffix, language in ((".py", "PyPy 3-64"), (".cpp", "GNU G++17 7.3.0")):
            with self.subTest(suffix=suffix):
                identifier = 1 if suffix == ".py" else 2
                code = self.root / ("solution" + suffix)
                code.write_text("solution", encoding="utf-8")
                waiting = raw_record(identifier, verdict="TESTING", language=language)
                accepted = raw_record(identifier, language=language)
                result, events = self.watch(code, [[], [waiting], [accepted]])
                self.assertEqual(result["status"], "confirmed")
                self.assertFalse(result["pending_verdict"])
                self.assertTrue(result["code_linked"])
                row, = self.store.problems()
                self.assertEqual((row["outcome"], row["failure_mode"], row["key_insight"]), ("", "", ""))
                self.assertEqual(row["code_path"], str(code))
                self.assertEqual(row["submission_count"], identifier)

    def test_cancelled_or_not_yet_visible_submission_creates_no_record(self):
        code = self.root / "solution.cpp"
        code.write_text("int main() {}", encoding="utf-8")
        old = raw_record()
        old["creationTimeSeconds"] -= 2
        result, _ = self.watch(code, [[old]])
        self.assertEqual(result["status"], "not-confirmed")
        self.assertEqual(self.store.stats()["recorded_submissions"], 0)

    def test_ambiguous_submissions_are_counted_without_guessing_a_file(self):
        code = self.root / "solution.py"
        code.write_text("pass", encoding="utf-8")
        result, _ = self.watch(code, [[raw_record(1), raw_record(2)]])
        self.assertFalse(result["code_linked"])
        self.assertEqual(self.store.problems()[0]["submission_count"], 2)
        self.assertIsNone(self.store.problems()[0]["code_path"])

    def test_language_mismatch_cannot_link_wrong_source(self):
        code = self.root / "solution.py"
        code.write_text("pass", encoding="utf-8")
        result, _ = self.watch(code, [[raw_record(language="GNU G++20")]])
        self.assertFalse(result["code_linked"])
        self.assertIsNone(self.store.problems()[0]["code_path"])

    def test_same_second_receipt_does_not_prove_which_file_was_submitted(self):
        code = self.root / "solution.py"
        code.write_text("pass", encoding="utf-8")
        raw = raw_record()
        raw["creationTimeSeconds"] -= 1
        result, _ = self.watch(code, [[raw]])
        self.assertFalse(result["code_linked"])
        self.assertEqual(self.store.stats()["recorded_submissions"], 1)
        self.assertIsNone(self.store.problems()[0]["code_path"])

    def test_sync_is_idempotent_and_preserves_partial_review(self):
        sync_account(self.store, "example_user", fetch_page=lambda start,count: [raw_record()] if start == 1 else [])
        self.store.save_review("codeforces:1903:A", failure_mode="missed-insight")
        result = sync_account(self.store, "example_user", fetch_page=lambda start,count: [raw_record()] if start == 1 else [])
        self.assertEqual(result["added"], 0)
        self.assertEqual(self.store.problems()[0]["failure_mode"], "missed-insight")
        self.assertEqual(self.store.problems()[0]["outcome"], "")

    def test_confirmed_cph_submission_also_catches_missed_account_submissions(self):
        code = self.root / 'solution.py'
        code.write_text('pass', encoding='utf-8')
        self.store.record_submissions([raw_record(1)])
        self.store.save_review('codeforces:1903:A', key_insight='Preserve my review')
        write_config(self.root, {'handle':'example_user', 'history_complete':True, 'synced_through_id':1})
        rows = [raw_record(i) for i in (3, 2, 1)]
        with patch('cp_log.bridge.account_page', return_value=[rows[0]]), \
             patch('cp_log.sync.account_page', return_value=rows):
            result = execute({'action':'watch', 'problem_id':'codeforces:1903:A',
                'code_path':str(code), 'started_at':1700000000}, self.root, self.root,
                emit_event=lambda event:None)
        self.assertEqual(result['status'], 'confirmed')
        self.assertEqual(result['account_sync'], 'synced')
        self.assertEqual(result['stats']['recorded_submissions'], 3)
        self.assertEqual(self.store.stats()['recorded_submissions'], 3)
        self.assertEqual(self.store.problems()[0]['key_insight'], 'Preserve my review')
        self.assertEqual(self.store.problems()[0]['code_path'], str(code))

    def test_failed_account_catchup_keeps_the_confirmed_cph_submission_saved(self):
        code = self.root / 'solution.cpp'
        code.write_text('int main() {}', encoding='utf-8')
        write_config(self.root, {'handle':'example_user'})
        with patch('cp_log.bridge.account_page', return_value=[raw_record(language='GNU G++17')]), \
             patch('cp_log.bridge.sync_account', side_effect=APIError('offline')):
            result = execute({'action':'watch', 'problem_id':'codeforces:1903:A',
                'code_path':str(code), 'started_at':1700000000}, self.root, self.root,
                emit_event=lambda event:None)
        self.assertEqual(result['status'], 'confirmed')
        self.assertEqual(result['sync_error'], 'offline')
        self.assertEqual(self.store.stats()['recorded_submissions'], 1)

    def test_timeout_keeps_confirmed_submission_and_its_pending_verdict(self):
        code = self.root / "solution.py"
        code.write_text("pass", encoding="utf-8")
        result, _ = self.watch(code, [[raw_record(verdict=None)]])
        self.assertEqual(result["status"], "recorded-pending")
        self.assertEqual(self.store.stats()["recorded_submissions"], 1)
        self.assertEqual(self.store.stats()["accepted_problems"], 0)

    def test_temporary_api_failure_retries_within_the_same_finite_window(self):
        code = self.root / "solution.cpp"
        code.write_text("int main() {}", encoding="utf-8")
        calls = []
        def fetch(handle):
            calls.append(self.clock)
            if len(calls) == 1:
                raise APIError("Call limit exceeded")
            return [raw_record(language="GNU G++17")]
        result = watch_submission(self.store, "example_user", problem_id="codeforces:1903:A",
            code_path=code, started_at=1700000000, fetch=fetch,
            monotonic=lambda: self.clock, sleep=self.sleep, max_seconds=18)
        self.assertEqual(calls, [0, 6])
        self.assertEqual(result["status"], "confirmed")
        self.assertEqual(self.store.stats()["recorded_submissions"], 1)


if __name__ == "__main__":
    unittest.main()
