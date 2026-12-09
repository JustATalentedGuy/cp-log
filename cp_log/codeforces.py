"""Paged public submission metadata; no keys, source downloads or problem index."""

import json
import re
import socket
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

from .store import normalize_submission
from .sync_state import file_lock


class APIError(RuntimeError):
    pass


def validate_handle(handle):
    if not isinstance(handle, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,24}", handle):
        raise ValueError("Enter a Codeforces handle (3–24 letters, digits, _, - or .)")
    return handle


def submission_page(handle, *, start=1, count=100, opener=urllib.request.urlopen):
    validate_handle(handle)
    if type(count) is not int or not 1 <= count <= 1000:
        raise ValueError("A request must contain between 1 and 1000 submissions")
    if type(start) is not int or start < 1:
        raise ValueError("The submission page position must be positive")
    params = urllib.parse.urlencode({"handle": handle, "from": start, "count": count})
    request = urllib.request.Request(
        f"https://codeforces.com/api/user.status?{params}",
        headers={"User-Agent": "CP-Log/0.4.1 (local problem log)", "Accept": "application/json"},
    )
    try:
        with opener(request, timeout=10) as response:
            content = response.read(8_000_001)
        if len(content) > 8_000_000:
            raise APIError("Codeforces returned an unexpectedly large response")
        result = json.loads(content)
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as error:
        raise APIError("Codeforces is unavailable. Saved data is safe; try Sync later.") from error
    except (json.JSONDecodeError, UnicodeError) as error:
        raise APIError("Codeforces returned an unreadable response. Try Sync later.") from error
    if not isinstance(result, dict) or result.get("status") != "OK":
        reason = result.get("comment", "Invalid response") if isinstance(result, dict) else "Invalid response"
        raise APIError(f"Codeforces: {str(reason)[:300]}")
    rows = result.get("result")
    if not isinstance(rows, list) or len(rows) > count:
        raise APIError("Codeforces returned an invalid submission list")
    for row in rows:
        try:
            normalize_submission(row)
        except (ValueError, TypeError) as error:
            raise APIError("Codeforces returned unsupported problem metadata; this page was not imported.") from error
        author = row.get("author")
        members = author.get("members", []) if isinstance(author, dict) else []
        if not isinstance(members, list):
            raise APIError("Invalid submission author metadata")
        if not any(isinstance(member, dict) and
                   str(member.get("handle", "")).casefold() == handle.casefold() for member in members):
            raise APIError("Submission author does not match the configured handle")
    return rows


def recent_submissions(handle, *, count=100, opener=urllib.request.urlopen):
    return submission_page(handle, count=count, opener=opener)


def problemset_page(directory, *, opener=urllib.request.urlopen):
    """Fetch current public ratings/tags for all Codeforces problems, if requested."""
    with file_lock(Path(directory) / ".api.lock", wait=20) as acquired:
        if not acquired:
            raise APIError("Codeforces is being checked by another command. Try Sync shortly.")
        started = time.monotonic()
        try:
            request = urllib.request.Request(
                "https://codeforces.com/api/problemset.problems",
                headers={"User-Agent": "CP-Log/0.4 (local problem log)", "Accept": "application/json"},
            )
            with opener(request, timeout=20) as response:
                content = response.read(32_000_001)
            if len(content) > 32_000_000:
                raise APIError("Codeforces problem metadata response is too large")
            result = json.loads(content)
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as error:
            raise APIError("Codeforces problem ratings are unavailable right now. Saved data is safe; refresh later.") from error
        except (json.JSONDecodeError, UnicodeError) as error:
            raise APIError("Codeforces returned unreadable problem metadata. Saved data is safe; refresh later.") from error
        finally:
            time.sleep(max(0, 2.1 - (time.monotonic() - started)))
    if not isinstance(result, dict) or result.get("status") != "OK":
        reason = result.get("comment", "Invalid response") if isinstance(result, dict) else "Invalid response"
        raise APIError(f"Codeforces problem metadata: {str(reason)[:250]}")
    body = result.get("result")
    rows = body.get("problems") if isinstance(body, dict) else None
    if not isinstance(rows, list) or len(rows) > 250_000:
        raise APIError("Codeforces returned an invalid problem metadata list")
    for row in rows:
        if not isinstance(row, dict):
            raise APIError("Codeforces returned invalid problem metadata")
        rating, tags = row.get("rating"), row.get("tags", [])
        if (rating is not None and (type(rating) is not int or rating < 0)) or not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
            raise APIError("Codeforces returned invalid rating or tag metadata")
    return rows


def account_page(handle, directory, *, start=1, count=100):
    # Serialize requests across the local page, explicit sync and CPH checker.
    with file_lock(Path(directory) / ".api.lock", wait=20) as acquired:
        if not acquired:
            raise APIError("Codeforces is being checked by another command. Try Sync shortly.")
        started = time.monotonic()
        try:
            return submission_page(handle, start=start, count=count)
        finally:
            time.sleep(max(0, 2.1 - (time.monotonic() - started)))
