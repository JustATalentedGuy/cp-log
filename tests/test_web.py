import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
from urllib.parse import urlsplit
import zipfile

from cp_log.store import Store
from cp_log.web import make_server
from cp_log.sync_state import write_config
from test_store import submission


class LocalPageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cp-log-web-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        store = Store(self.root / "log.sqlite", self.root)
        store.record_submissions([submission()])
        self.server = make_server(store)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        url = urlsplit(self.server.url)
        self.origin = f"http://127.0.0.1:{url.port}"
        self.token = url.fragment

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def get(self, route, *, auth=True, extra=None):
        headers = {"Authorization": "Bearer " + self.token} if auth else {}
        headers.update(extra or {})
        return urllib.request.urlopen(urllib.request.Request(self.origin + route, headers=headers), timeout=3)

    def test_local_assets_and_authenticated_log(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        with self.get("/") as response:
            self.assertIn("Problem Log", response.read().decode())
            self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
            self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        with self.get("/api/log") as response:
            data = json.load(response)
            self.assertEqual(data["stats"]["problems"], 1)
            self.assertEqual(data["problems"][0]["outcome"], "")
            self.assertNotIn("code_path", data["problems"][0])

    def test_personal_data_requires_session_and_rejects_cross_origin_or_rebound_host(self):
        for auth, headers in ((False, {}), (True, {"Origin": "https://other.test"}),
                              (True, {"Host": "attacker.test"}), (True, {"Authorization": "Bearer wrong"})):
            with self.subTest(headers=headers), self.assertRaises(urllib.error.HTTPError) as failure:
                self.get("/api/log", auth=auth, extra=headers)
            self.assertEqual(failure.exception.code, 403)

    def test_export_is_real_xlsx_and_cannot_read_arbitrary_files(self):
        with self.get("/api/export") as response:
            self.assertIn("spreadsheetml.sheet", response.headers["Content-Type"])
            with zipfile.ZipFile(io.BytesIO(response.read())) as workbook:
                self.assertIn("xl/tables/table1.xml", workbook.namelist())
        for route in ("/../cp_log/store.py", "/api/open?path=C:/Windows/notepad.exe", "/config.json"):
            with self.subTest(route=route), self.assertRaises(urllib.error.HTTPError) as failure:
                self.get(route)
            self.assertEqual(failure.exception.code, 404)

    def test_refresh_starts_one_finite_account_catchup_with_authentication(self):
        write_config(self.root, {'handle': 'example_user'})
        release = threading.Event()
        def sync(store, handle, **kwargs):
            self.assertEqual(handle, 'example_user')
            release.wait(2)
            return {'status':'synced','history_complete':True,'added':0,'stats':store.stats()}
        with patch('cp_log.web.sync_account', side_effect=sync) as account:
            headers={'Authorization':'Bearer '+self.token}
            try:
                for _ in range(2):
                    with urllib.request.urlopen(urllib.request.Request(self.origin+'/api/sync',data=b'',headers=headers),timeout=3) as response:
                        self.assertEqual(response.status,202)
                        self.assertTrue(json.load(response)['running'])
                self.assertEqual(account.call_count,1)
            finally:
                release.set()
                deadline = time.monotonic() + 3
                while True:
                    with self.get('/api/log') as response:
                        running = json.load(response)['account_sync']['running']
                    if not running:
                        break
                    if time.monotonic() >= deadline:
                        self.fail('Finite account update did not finish before cleanup')
                    time.sleep(.01)

    def test_untrusted_page_cannot_trigger_account_api_requests(self):
        with self.assertRaises(urllib.error.HTTPError) as failure:
            urllib.request.urlopen(urllib.request.Request(self.origin+'/api/sync',data=b''),timeout=3)
        self.assertEqual(failure.exception.code,403)
