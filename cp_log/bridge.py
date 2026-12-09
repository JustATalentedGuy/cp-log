"""One JSON request on stdin, JSON responses on stdout, then exit.

VS Code starts this only for explicit commands. There is no listening socket or
long-running daemon. Submission checks and paged account imports are finite.
"""

import json
from pathlib import Path

from .codeforces import APIError, account_page, validate_handle
from .store import CODECHEF_VERDICTS, FAILURE_MODES, OUTCOMES, Store
from .sync import sync_account, watch_submission
from .excel import refresh_export
from .sync_state import read_config, write_config


def emit(value):
    print(json.dumps(value, ensure_ascii=True), flush=True)


def execute(request, workspace, data_dir, *, emit_event=emit):
    if not isinstance(request, dict):
        raise ValueError("Expected a JSON object")
    action = request.get("action")
    if action not in ("configure", "state", "sync", "watch", "review", "export", "manual_codechef"):
        raise ValueError("Unknown CP Log action")
    data_dir = Path(data_dir)
    config = read_config(data_dir)
    store = Store(data_dir / "log.sqlite", workspace)
    if action == "configure":
        handle = request.get("handle", "")
        if not isinstance(handle, str):
            raise ValueError("Codeforces handle must be text")
        handle = validate_handle(handle.strip())
        old_handle = config.get("handle", "")
        if old_handle and old_handle.casefold() != handle.casefold() and store.stats()["recorded_submissions"]:
            raise ValueError("This log already belongs to another handle. Use a separate log for another account.")
        latest = read_config(data_dir) if not old_handle or old_handle.casefold() == handle.casefold() else {}
        write_config(data_dir, {**latest, "handle": handle})
        return {"status": "configured", "handle": handle}
    if action == "state":
        return {"handle": config.get("handle", ""), "problems": store.problems(),
                "stats": store.stats(), "outcomes": OUTCOMES, "failure_modes": FAILURE_MODES,
                "codechef_verdicts": CODECHEF_VERDICTS,
                "history_complete": config.get("history_complete", False)}
    if action == "export":
        return {"status": "exported", **refresh_export(store, force=True)}
    if action == "review":
        fields = request.get("fields", {})
        if not isinstance(fields, dict):
            raise ValueError("Review fields must be an object")
        store.save_review(request["problem_id"], **fields)
        return {"status": "saved", **refresh_export(store)}
    if action == "manual_codechef":
        receipt = store.record_manual_codechef(code=request.get("code"), verdict=request.get("verdict"),
                                               submitted_at=request.get("submitted_at"))
        return {"status": "recorded-manually", **receipt, **refresh_export(store)}
    handle = config.get("handle", "")
    if not handle:
        raise ValueError("Use CP Log: Set Codeforces Handle once before logging submissions.")
    if action == "sync":
        try:
            result = sync_account(store, handle, full=request.get("full") is True, emit=emit_event)
        finally:
            refresh_export(store)  # Partial successful pages remain browsable/exportable too.
        return {**result, **refresh_export(store)}
    def report(event):
        if event.get("status") in ("confirmed", "recorded-pending"):
            event.update(refresh_export(store))
        emit_event(event)
    result = watch_submission(store, handle, problem_id=request["problem_id"],
                            code_path=request["code_path"], started_at=request["started_at"], emit=report,
                            fetch=lambda account: account_page(account, data_dir))
    if result["status"] in ("confirmed", "recorded-pending"):
        try:
            result["account_sync"] = sync_account(store, handle, emit=emit_event)["status"]
        except APIError as error:
            result["sync_error"] = str(error)  # The confirmed submission is already safely saved.
        result.update(stats=store.stats(), **refresh_export(store))
    return result
