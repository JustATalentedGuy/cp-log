"""Explicit sync and a finite post-submit check. No review input is requested."""

import time
from pathlib import Path

from .codeforces import APIError, account_page, problemset_page, recent_submissions
from .store import normalize_submission
from .sync_state import file_lock, read_config, write_config


PENDING = (None, "", "SUBMITTED", "TESTING")


def sync_account(store, handle, *, full=False, fetch_page=None, emit=lambda event: None,
                 sleep=time.sleep, fetch_problemset=None, clock=time.time):
    """Import to the real end once, then page back to the last completed sync.

    Watched/new IDs in SQLite never substitute for this checkpoint: an earlier
    account gap still has to be traversed. Commit each page but advance the marker
    only after reaching the previous complete boundary or the actual API end.
    """
    directory = store.database.parent
    with file_lock(directory / ".sync.lock") as acquired:
        if not acquired:
            return {"status": "sync-in-progress", "stats": store.stats()}
        config = read_config(directory)
        if config.get("handle", handle).casefold() != handle.casefold():
            raise ValueError("The log belongs to another Codeforces handle")
        complete = config.get("history_complete") is True
        marker = config.get("synced_through_id", 0) if complete and not full else 0
        if type(marker) is not int or marker < 0:
            marker = 0
        boundary = marker
        pending = store.oldest_pending_id()
        if boundary and pending:
            boundary = min(boundary, pending)
        page_size = 100 if marker else 1000
        fetch = fetch_page or (lambda start, count: account_page(handle, directory, start=start, count=count))
        position = 1
        added = fetched = pages = newest = repeated = 0
        seen = set()
        reached_end = False
        while True:
            rows = None
            for attempt in range(3):
                try:
                    rows = fetch(position, page_size)
                    break
                except APIError as error:
                    emit({"status": "syncing", "pages": pages, "fetched": fetched,
                          "message": str(error), "retrying": True})
                    if attempt == 2:
                        raise APIError("Account sync is incomplete. Saved pages and reviews are safe; retry Sync to continue.") from error
                    sleep(2.1 * (attempt + 1))
            if not isinstance(rows, list) or len(rows) > page_size:
                raise APIError("Invalid history page; sync was not marked complete")
            if not rows:
                reached_end = True
                break
            ids = {normalize_submission(raw)["submission_id"] for raw in rows}
            if pages == 0:
                newest = max(ids)
            repeated = repeated + 1 if ids.issubset(seen) else 0
            if repeated >= 2:
                raise APIError("Codeforces repeated the same page; history sync remains incomplete")
            added += store.record_submissions(rows)
            fetched += len(rows)
            pages += 1
            seen.update(ids)
            emit({"status": "syncing", "pages": pages, "fetched": fetched, "added": added})
            if boundary and min(ids) <= boundary:
                break
            # Advance by actual returned length: a server-side page cap or short
            # page must not silently truncate the account. Only an empty page ends
            # a full import. Duplicate IDs caused by shifting pages are harmless.
            position += len(rows)
        latest = read_config(directory)
        if latest.get("handle", handle).casefold() != handle.casefold():
            raise ValueError("Account changed during sync; completion was not saved")
        metadata_updated = 0
        metadata_error = ""
        metadata_checked = latest.get("problem_metadata_checked_at", 0)
        if type(metadata_checked) is not int or metadata_checked > clock():
            metadata_checked = 0
        if store.problems_needing_metadata_refresh() and clock() - metadata_checked >= 7 * 86400:
            try:
                records = (fetch_problemset or (lambda: problemset_page(directory)))()
                metadata_updated = store.update_problem_metadata(records)
                latest["problem_metadata_checked_at"] = int(clock())
            except APIError as error:
                metadata_error = str(error)
        latest.update(handle=handle, history_complete=complete or reached_end,
                      synced_through_id=max(latest.get("synced_through_id", 0), newest))
        write_config(directory, latest)
        return {"status": "synced", "mode": "catch-up" if marker else "full history",
                "history_complete": latest["history_complete"], "added": added,
                "fetched": fetched, "pages": pages, "metadata_updated": metadata_updated,
                "metadata_error": metadata_error, "stats": store.stats()}


def _matches_language(raw, suffix):
    # Used only to avoid associating a Python file with a C++ submission (or vice
    # versa); language is not an additional persisted problem field.
    language = str(raw.get("programmingLanguage", "")).casefold()
    return ("python" in language or "pypy" in language) if suffix == ".py" else ("c++" in language or "g++" in language)


def watch_submission(store, handle, *, problem_id, code_path, started_at,
                     fetch=recent_submissions, emit=lambda event: None,
                     monotonic=time.monotonic, sleep=time.sleep, max_seconds=120):
    if type(started_at) is not int or started_at <= 0:
        raise ValueError("Invalid submission start time")
    path = store._code_path(code_path)
    suffix = Path(path).suffix.lower()
    if suffix not in (".py", ".cpp", ".cc", ".cxx"):
        raise ValueError("Submit & Log supports Python and C++ solution files")
    existing = store.known_submission_ids()
    deadline = monotonic() + min(max_seconds, 120)
    confirmed = set()
    last_error = ""
    while monotonic() < deadline:
        try:
            raw_rows = fetch(handle)
            last_error = ""
        except APIError as error:
            last_error = str(error)
            remaining = deadline - monotonic()
            if remaining > 0:
                sleep(min(6, remaining))
            continue
        matches = [raw for raw in raw_rows
                   if normalize_submission(raw)["problem_id"] == problem_id
                   and raw["creationTimeSeconds"] >= started_at
                   and (raw["id"] not in existing or raw["id"] in confirmed)]
        if matches:
            # Multiple possible submissions are real records, but are not enough
            # evidence to guess which local file was submitted in which attempt.
            candidates = [raw for raw in matches if _matches_language(raw, suffix)]
            # Official timestamps have second precision. A record in the click's
            # same second could precede it, so retain the real record without
            # claiming that it proves this file was submitted.
            links = ({candidates[0]["id"]: path}
                     if len(matches) == len(candidates) == 1
                     and candidates[0]["creationTimeSeconds"] > started_at else {})
            store.record_submissions(matches, code_links=links)
            confirmed.update(raw["id"] for raw in matches)
            pending = any(raw.get("verdict") in PENDING for raw in matches)
            event = {"status": "confirmed", "problem_id": problem_id,
                     "pending_verdict": pending, "code_linked": bool(links),
                     "stats": store.stats()}
            emit(event)
            if not pending:
                return event
        remaining = deadline - monotonic()
        if remaining > 0:
            sleep(min(6, remaining))
    event = {"status": "recorded-pending" if confirmed else "not-confirmed",
             "problem_id": problem_id, "stats": store.stats()}
    if last_error:
        event["reason"] = last_error
    emit(event)
    return event
