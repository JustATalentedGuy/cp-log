"""Local viewing/export and finite account catch-up, started only by Open Log."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
from urllib.parse import urlsplit

from .excel import OUTPUT_NAME, export_pending, refresh_export
from .presentation import log_payload
from .sync import sync_account
from .sync_state import read_config
from .codeforces import APIError


ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/model.js": ("model.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8")}


class AccountUpdate:
    """A single finite catch-up on page opening/Refresh, never an idle poller."""
    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()
        self.state = {"running": False}

    def snapshot(self):
        with self.lock:
            return dict(self.state)

    def start(self):
        handle = read_config(self.store.database.parent).get("handle")
        if not handle:
            return
        with self.lock:
            if self.state["running"]:
                return
            self.state = {"running": True, "fetched": 0}
        def progress(event):
            with self.lock:
                self.state.update(fetched=event.get("fetched", 0))
        def update():
            try:
                result = sync_account(self.store, handle, emit=progress)
                if result["status"] == "sync-in-progress":
                    raise APIError("Another window is syncing this account. Refresh after it finishes.")
                with self.lock:
                    self.state.update(result)
            except (APIError, OSError, ValueError) as error:
                with self.lock:
                    self.state["error"] = str(error)
            finally:
                refresh_export(self.store)
                with self.lock:
                    self.state["running"] = False
        threading.Thread(target=update, daemon=True).start()


def make_server(store):
    token = secrets.token_urlsafe(32)
    assets = Path(__file__).resolve().parent.parent / "web"
    account = AccountUpdate(store)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, status, content, content_type="application/json; charset=utf-8", *, download=False):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            if download:
                self.send_header("Content-Disposition", 'attachment; filename="Problem Log.xlsx"')
            self.end_headers()
            self.wfile.write(content)

        def json(self, status, value):
            self.send(status, json.dumps(value, ensure_ascii=True).encode())

        def authorized(self):
            host = f"127.0.0.1:{self.server.server_port}"
            return (self.headers.get("Host") == host and
                    self.headers.get("Origin", "http://" + host) == "http://" + host and
                    secrets.compare_digest(self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()))

        def do_POST(self):
            if not self.authorized():
                self.json(403, {"error": "Reopen the log from VS Code to connect securely."})
                return
            if urlsplit(self.path).path != "/api/sync":
                self.json(404, {"error": "Not found"})
                return
            account.start()
            self.json(202, account.snapshot())

        def do_GET(self):
            host = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get("Host") != host:
                self.json(403, {"error": "Invalid local host"})
                return
            route = urlsplit(self.path).path
            if route == "/favicon.ico":
                self.send(204, b"", "image/x-icon")
                return
            if route in ASSETS:
                file, content_type = ASSETS[route]
                self.send(200, (assets / file).read_bytes(), content_type)
                return
            if route not in ("/api/log", "/api/export"):
                self.json(404, {"error": "Not found"})
                return
            if not self.authorized():
                self.json(403, {"error": "Reopen the log from VS Code to connect securely."})
                return
            try:
                if route == "/api/log":
                    config = read_config(store.database.parent)
                    self.json(200, {**log_payload(store), "export_pending": export_pending(store),
                                   "account_sync": account.snapshot(), "account_configured": bool(config.get("handle")),
                                   "history_complete": config.get("history_complete", False)})
                else:
                    result = refresh_export(store, force=True)
                    if result["export_pending"]:
                        self.json(409, {"error": result["export_error"]})
                        return
                    self.send(200, (store.database.parent / OUTPUT_NAME).read_bytes(),
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", download=True)
            except (OSError, ValueError) as error:
                self.json(503, {"error": f"The saved log is temporarily unavailable: {error}"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.url = f"http://127.0.0.1:{server.server_port}/#{token}"
    return server


def serve(store, *, owner_pipe=None):
    refresh_export(store)
    server = make_server(store)
    if owner_pipe:
        def watch_owner():
            owner_pipe.read()  # EOF when VS Code closes, including a crashed window.
            server.shutdown()
        threading.Thread(target=watch_owner, daemon=True).start()
    print(json.dumps({"url": server.url}), flush=True)
    try:
        server.serve_forever(poll_interval=.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
