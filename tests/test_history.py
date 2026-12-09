import json
from pathlib import Path
import tempfile
import unittest

from cp_log.codeforces import APIError
from cp_log.store import Store
from cp_log.sync import sync_account
from cp_log.sync_state import file_lock, read_config, write_config
from test_store import submission


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cp-log-history-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.store = Store(self.root / "log.sqlite", self.root)
        write_config(self.root, {"handle": "example_user"})

    def test_full_import_does_not_stop_at_known_ids_or_short_pages(self):
        rows = [submission(i, number=1903+i%20) for i in range(1205, 0, -1)]
        self.store.record_submissions([rows[0]])
        self.store.save_review("codeforces:1908:A", key_insight="Keep this review")
        calls = []
        def fetch(start, count):
            calls.append((start, count))
            return rows[start-1:start-1+min(count, 400)] # Server returns fewer than requested.
        result = sync_account(self.store, "example_user", fetch_page=fetch)
        self.assertEqual(result["stats"]["recorded_submissions"], 1205)
        self.assertTrue(result["history_complete"])
        self.assertEqual(calls[-1][0], 1206)  # An actual empty page, not the first short page.
        self.assertEqual(next(row for row in self.store.problems() if row["problem_id"]=="codeforces:1908:A")["key_insight"], "Keep this review")

    def test_interruption_commits_pages_but_never_advances_the_checkpoint(self):
        first = [submission(i) for i in range(200, 100, -1)]
        def fail_later(start, count):
            if start == 1: return first
            raise APIError("offline")
        with self.assertRaises(APIError):
            sync_account(self.store, "example_user", fetch_page=fail_later, sleep=lambda seconds: None)
        self.assertEqual(self.store.stats()["recorded_submissions"], 100)
        self.assertNotIn("synced_through_id", read_config(self.root))
        all_rows = [submission(i) for i in range(200, 0, -1)]
        result = sync_account(self.store, "example_user", fetch_page=lambda start,count: all_rows[start-1:start-1+count])
        self.assertEqual(result["added"], 100)
        self.assertEqual(result["stats"]["recorded_submissions"], 200)

    def test_incremental_sync_catches_more_than_one_page_and_ignores_watched_max_id(self):
        self.store.record_submissions([submission(10)])
        write_config(self.root, {"handle": "example_user", "history_complete": True, "synced_through_id": 10})
        self.store.record_submissions([submission(230)]) # CPH observed newest; gap remains.
        rows = [submission(i) for i in range(230, 9, -1)]
        calls=[]
        def fetch(start,count):
            calls.append(start)
            return rows[start-1:start-1+count]
        result=sync_account(self.store,"example_user",fetch_page=fetch)
        self.assertEqual(calls,[1,101,201])
        self.assertEqual(result["stats"]["recorded_submissions"],221)
        self.assertEqual(read_config(self.root)["synced_through_id"],230)
        self.assertEqual(sync_account(self.store,"example_user",fetch_page=fetch)["added"],0)

    def test_pending_verdict_below_checkpoint_is_refreshed(self):
        self.store.record_submissions([submission(1, verdict="TESTING"), submission(200)])
        write_config(self.root,{"handle":"example_user","history_complete":True,"synced_through_id":200})
        rows=[submission(i) for i in range(200,0,-1)]
        sync_account(self.store,"example_user",fetch_page=lambda start,count:rows[start-1:start-1+count])
        self.assertIsNone(self.store.oldest_pending_id())

    def test_repeated_api_pages_fail_instead_of_claiming_completion(self):
        with self.assertRaises(APIError):
            sync_account(self.store,"example_user",fetch_page=lambda start,count:[submission(1)])
        self.assertNotIn("history_complete",read_config(self.root))

    def test_unrated_problem_metadata_refreshes_weekly_without_reimporting_all_submissions(self):
        raw = submission(1)
        raw["problem"].pop("rating")
        raw["problem"]["tags"] = []
        self.store.record_submissions([raw])
        write_config(self.root, {"handle": "example_user", "history_complete": True, "synced_through_id": 1})
        problemset = [{"contestId": 1903, "index": "A", "name": "Halloumi Boxes", "rating": 1200, "tags": ["math", "greedy"]}]
        calls = []
        def refresh_metadata():
            calls.append(True)
            return problemset
        def run(at):
            return sync_account(self.store, "example_user", fetch_page=lambda start, count: [raw],
                                fetch_problemset=refresh_metadata, clock=lambda: at)

        result = run(1_800_000_000)
        row, = self.store.problems()
        self.assertEqual(result["metadata_updated"], 1)
        self.assertEqual((row["rating"], row["tags"]), (1200, ["math", "greedy"]))
        self.assertEqual(len(calls), 1)

    def test_metadata_refresh_failure_does_not_fail_submission_sync_or_advance_its_own_cache(self):
        raw = submission(1)
        raw["problem"].pop("rating")
        raw["problem"]["tags"] = []
        self.store.record_submissions([raw])
        write_config(self.root, {"handle": "example_user", "history_complete": True, "synced_through_id": 1})
        result = sync_account(self.store, "example_user", fetch_page=lambda start, count: [raw],
                              fetch_problemset=lambda: (_ for _ in ()).throw(APIError("offline")),
                              clock=lambda: 1_800_000_000)
        self.assertEqual(result["status"], "synced")
        self.assertIn("offline", result["metadata_error"])
        self.assertNotIn("problem_metadata_checked_at", read_config(self.root))

    def test_concurrent_job_returns_busy_and_locks_release_after_failure(self):
        with file_lock(self.root/'.sync.lock') as acquired:
            self.assertTrue(acquired)
            result=sync_account(self.store,"example_user",fetch_page=lambda start,count:[])
            self.assertEqual(result['status'],'sync-in-progress')
        self.assertEqual(sync_account(self.store,"example_user",fetch_page=lambda start,count:[])['status'],'synced')

    def test_overlapping_shifted_pages_do_not_double_count(self):
        pages={1:[submission(4),submission(3)],3:[submission(3),submission(2)],5:[submission(1)],6:[]}
        result=sync_account(self.store,"example_user",fetch_page=lambda start,count:pages[start])
        self.assertEqual(result['stats']['recorded_submissions'],4)
        self.assertEqual(result['added'],4)
        newer=[submission(i) for i in range(5,0,-1)]
        result=sync_account(self.store,'example_user',fetch_page=lambda start,count:newer[start-1:start-1+count])
        self.assertEqual(result['added'],1)
        self.assertEqual(read_config(self.root)['synced_through_id'],5)
