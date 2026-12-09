"""Read-only display values shared by the webpage and spreadsheet export."""

from pathlib import Path
import json
import re
from urllib.parse import quote, urlsplit

from .store import FAILURE_MODES, OUTCOMES


def cph_code_links(store):
    """Resolve old synced problems from exact CPH URLs, never fuzzy filenames.

    Read only the conventional .cph metadata folder during an explicit view/export.
    No crawl, persistent index or source snapshots; two distinct candidates stay
    ambiguous. An observed stored file always takes precedence over this fallback.
    """
    choices = {}
    directory = store.workspace / ".cph"
    if not directory.is_dir():
        return {}
    for metadata in directory.glob("*.prob"):
        try:
            if metadata.stat().st_size > 2_000_000:
                continue
            raw = json.loads(metadata.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not isinstance(raw.get("url"), str) or not isinstance(raw.get("srcPath"), str):
                continue
            url = urlsplit(raw["url"])
            codechef = url.scheme == "https" and url.hostname in ("codechef.com", "www.codechef.com")
            codeforces = url.scheme in ("http", "https") and (url.hostname == "codeforces.com" or (url.hostname or "").endswith(".codeforces.com"))
            if not (codechef or codeforces):
                continue
            if codechef:
                match = re.fullmatch(r"/problems/([A-Z0-9_]+)/?", url.path, re.I)
                if not match:
                    continue
                key = f"codechef:{match[1].upper()}"
            else:
                match = re.fullmatch(r"/(?:contest|gym)/(\d+)/problem/([a-zA-Z][a-zA-Z0-9]*)/?", url.path) or re.fullmatch(r"/problemset/(?:problem|gymProblem)/(\d+)/([a-zA-Z][a-zA-Z0-9]*)/?", url.path)
                if not match:
                    continue
                key = f"codeforces:{int(match[1])}:{match[2].upper()}"
            code = Path(store._code_path(raw["srcPath"]))
            choices.setdefault(key, set()).add(code)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return {key: next(iter(paths)) for key, paths in choices.items() if len(paths) == 1}


def display_rows(store):
    rows = store.problems()
    fallback = None
    for row in rows:
        row["code_uri"] = None
        row["code_name"] = None
        raw_path = row.pop("code_path", None)
        code = None
        if raw_path:
            try:
                code = Path(store._code_path(raw_path))
            except (OSError, ValueError):
                pass
        if code is None:
            if fallback is None:
                fallback = cph_code_links(store)
            code = fallback.get(row["problem_id"])
        if code is not None:
            row["code_uri"] = "vscode://file/" + quote(code.as_posix(), safe="/:")
            row["code_name"] = code.name
        try:
            url = urlsplit(row["url"] if isinstance(row["url"], str) else "")
            if (url.scheme != "https" or url.username or url.password or
                not (url.hostname == "codeforces.com" or (url.hostname or "").endswith(".codeforces.com") or
                     url.hostname in ("codechef.com", "www.codechef.com"))):
                row["url"] = None
        except ValueError:
            row["url"] = None
    return rows


def log_payload(store):
    rows = display_rows(store)
    return {"workspace": store.workspace.name, "problems": rows,
            "stats": {"problems": len(rows), "accepted_problems": sum(row["accepted"] for row in rows),
                      "recorded_submissions": sum(row["submission_count"] for row in rows)},
            "outcomes": OUTCOMES, "failure_modes": FAILURE_MODES}
