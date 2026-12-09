"""The complete log model: problems, confirmed submissions and three review fields.

No listeners, network calls, environment setup or database writes happen on import.
The caller explicitly creates a Store when a CP Log command needs it.
"""

from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3


OUTCOMES = ("Solved-unaided", "Solved-after-hint", "Solved-after-editorial", "Unsolved")
FAILURE_MODES = (
    "misread", "wrong-approach", "missed-technique", "missed-insight", "edge-case",
    "implementation", "time-pressure", "overcomplicated",
)
CODECHEF_VERDICTS = ("OK", "WRONG_ANSWER", "TIME_LIMIT_EXCEEDED", "RUNTIME_ERROR",
                     "COMPILATION_ERROR", "OTHER")

SCHEMA = """
CREATE TABLE IF NOT EXISTS problems (
    problem_id TEXT PRIMARY KEY,
    platform TEXT NOT NULL DEFAULT 'codeforces',
    url TEXT NOT NULL,
    name TEXT NOT NULL,
    rating INTEGER,
    tags TEXT NOT NULL DEFAULT '[]',
    imported_date TEXT,
    code_path TEXT,
    outcome TEXT NOT NULL DEFAULT '',
    failure_mode TEXT NOT NULL DEFAULT '',
    key_insight TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS submissions (
    submission_id INTEGER PRIMARY KEY,
    problem_id TEXT NOT NULL REFERENCES problems(problem_id),
    submitted_at INTEGER NOT NULL,
    verdict TEXT
);
CREATE INDEX IF NOT EXISTS submissions_by_problem
    ON submissions(problem_id, submitted_at, submission_id);
"""


def _positive_integer(value, label):
    if type(value) is not int or value <= 0:
        raise ValueError(f"{label} must be a positive integer")
    return value


def normalize_submission(raw):
    """Keep only required fields from a public Codeforces Submission object."""
    if not isinstance(raw, dict):
        raise ValueError("Invalid submission record")
    submission_id = _positive_integer(raw.get("id"), "submission ID")
    submitted_at = _positive_integer(raw.get("creationTimeSeconds"), "submission time")
    problem = raw.get("problem")
    if not isinstance(problem, dict):
        raise ValueError("Missing problem metadata")
    number = _positive_integer(problem.get("contestId"), "problem identifier")
    index = problem.get("index")
    if not isinstance(index, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", index):
        raise ValueError("Unsupported problem index")
    index = index.upper()
    name = problem.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing problem name")
    rating = problem.get("rating")
    if rating is not None and (type(rating) is not int or rating < 0):
        raise ValueError("Invalid problem rating")
    tags = problem.get("tags", [])
    if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
        raise ValueError("Invalid problem tags")
    verdict = raw.get("verdict")
    if verdict is not None and not isinstance(verdict, str):
        raise ValueError("Invalid submission verdict")
    # The numeric component is used only for identity/URL construction, never
    # persisted as a contest record or used to classify solving sessions.
    url = (f"https://codeforces.com/gym/{number}/problem/{index}" if number >= 100000
           else f"https://codeforces.com/problemset/problem/{number}/{index}")
    return {
        "submission_id": submission_id, "submitted_at": submitted_at,
        "problem_id": f"codeforces:{number}:{index}", "url": url,
        "name": name, "rating": rating, "tags": json.dumps(list(dict.fromkeys(tags))),
        "verdict": verdict,
    }


class Store:
    def __init__(self, database, workspace):
        self.database = Path(database)
        self.workspace = Path(workspace).resolve(strict=True)
        if not self.workspace.is_dir():
            raise ValueError("Workspace must be a directory")
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript(SCHEMA)
            columns = {row[1] for row in db.execute("PRAGMA table_info(problems)")}
            if "platform" not in columns:
                db.execute("ALTER TABLE problems ADD COLUMN platform TEXT NOT NULL DEFAULT 'codeforces'")

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.database, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _code_path(self, value):
        candidate = Path(value).resolve(strict=True)
        if not candidate.is_relative_to(self.workspace) or not candidate.is_file():
            raise ValueError("Code must be an existing file inside the workspace")
        return str(candidate)

    def record_submissions(self, submissions, *, code_links=None):
        """Atomically upsert confirmed official records, without touching reviews.

        code_links maps an exact submission ID to its observed local file. A caller
        must not supply an inferred filename or map every historical attempt to the
        currently active editor. Counts include only these deduplicated records.
        """
        records = [normalize_submission(raw) for raw in submissions]
        ids = {record["submission_id"] for record in records}
        links = code_links or {}
        if any(type(key) is not int or key not in ids for key in links):
            raise ValueError("Code links require an exact submission in this batch")
        paths = {key: self._code_path(value) for key, value in links.items()}
        added = 0
        with self.connection() as db:
            # Oldest first ensures the most recent metadata/path wins within a batch.
            for record in sorted(records, key=lambda item: (item["submitted_at"], item["submission_id"])):
                existing = db.execute(
                    "SELECT problem_id, submitted_at FROM submissions WHERE submission_id = ?",
                    (record["submission_id"],),
                ).fetchone()
                if existing and (existing["problem_id"] != record["problem_id"] or
                                 existing["submitted_at"] != record["submitted_at"]):
                    raise ValueError("An existing submission cannot change identity or timestamp")
                latest = db.execute(
                    "SELECT submitted_at, submission_id FROM submissions WHERE problem_id = ? "
                    "ORDER BY submitted_at DESC, submission_id DESC LIMIT 1",
                    (record["problem_id"],),
                ).fetchone()
                is_latest = not latest or (record["submitted_at"], record["submission_id"]) >= tuple(latest)
                db.execute(
                    "INSERT INTO problems(problem_id, platform, url, name, rating, tags) "
                    "VALUES(:problem_id, 'codeforces', :url, :name, :rating, :tags) ON CONFLICT DO NOTHING", record,
                )
                if is_latest:
                    db.execute(
                        "UPDATE problems SET url=:url, name=:name, "
                        "rating=COALESCE(:rating, rating), tags=:tags WHERE problem_id=:problem_id", record,
                    )
                db.execute(
                    "INSERT INTO submissions(submission_id, problem_id, submitted_at, verdict) "
                    "VALUES(:submission_id, :problem_id, :submitted_at, :verdict) "
                    "ON CONFLICT(submission_id) DO UPDATE SET "
                    "verdict=COALESCE(excluded.verdict, submissions.verdict)", record,
                )
                if record["submission_id"] in paths:
                    # A historical file can fill a missing link but must not replace
                    # an explicitly observed file from a newer submission.
                    db.execute(
                        "UPDATE problems SET code_path=? WHERE problem_id=? AND (? OR code_path IS NULL)",
                        (paths[record["submission_id"]], record["problem_id"], is_latest),
                    )
                added += int(existing is None)
        return added

    def record_manual_codechef(self, *, code, verdict, submitted_at):
        """Record a user-confirmed CodeChef receipt without pretending it came from an API."""
        if verdict not in CODECHEF_VERDICTS:
            raise ValueError("Choose a supported CodeChef verdict")
        if type(submitted_at) is not int or submitted_at <= 0:
            raise ValueError("Submission time must be a positive integer")
        if not isinstance(code, dict):
            raise ValueError("Missing CodeChef problem context")
        problem_id, url, name = code.get("problem_id"), code.get("url"), code.get("name")
        if not isinstance(problem_id, str) or not problem_id.startswith("codechef:"):
            raise ValueError("This is not a CodeChef problem")
        if not isinstance(url, str) or not re.fullmatch(r"https://(?:www\.)?codechef\.com/problems/[A-Za-z0-9_]+/?", url):
            raise ValueError("Unsupported CodeChef problem URL")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Missing CodeChef problem name")
        try:
            code_path = self._code_path(code.get("code_path"))
        except (TypeError, OSError) as error:
            raise ValueError("Code must be an existing file inside the workspace") from error
        if problem_id != "codechef:" + url.rstrip("/").rsplit("/", 1)[-1].upper():
            raise ValueError("CodeChef problem identity does not match its URL")
        with self.connection() as db:
            row = db.execute("SELECT code_path FROM problems WHERE problem_id=?", (problem_id,)).fetchone()
            if row:
                db.execute("UPDATE problems SET platform='codechef',url=?,name=?,code_path=? WHERE problem_id=?",
                           (url, name.strip(), code_path, problem_id))
            else:
                db.execute("INSERT INTO problems(problem_id,platform,url,name,code_path) VALUES(?,'codechef',?,?,?)",
                           (problem_id, url, name.strip(), code_path))
            # Official Codeforces IDs are positive. Negative local IDs keep manual
            # CodeChef receipts unique without fabricating an upstream ID.
            local_id = min(0, db.execute("SELECT COALESCE(MIN(submission_id),0) FROM submissions").fetchone()[0]) - 1
            db.execute("INSERT INTO submissions(submission_id,problem_id,submitted_at,verdict) VALUES(?,?,?,?)",
                       (local_id, problem_id, submitted_at, verdict))
        return {"problem_id": problem_id, "submission_id": local_id}

    def save_review(self, problem_id, **fields):
        """Edit only supplied review fields; empty strings explicitly clear them."""
        if set(fields) - {"outcome", "failure_mode", "key_insight"}:
            raise ValueError("Only Outcome, Failure Mode and Key Insight are editable")
        if "outcome" in fields and fields["outcome"] not in ("", *OUTCOMES):
            raise ValueError("Choose a supported Outcome")
        if "failure_mode" in fields and fields["failure_mode"] not in ("", *FAILURE_MODES):
            raise ValueError("Choose a supported Failure Mode")
        if "key_insight" in fields and not isinstance(fields["key_insight"], str):
            raise ValueError("Key Insight must be text")
        with self.connection() as db:
            if not db.execute("SELECT 1 FROM problems WHERE problem_id=?", (problem_id,)).fetchone():
                raise KeyError("This problem has not been logged")
            if fields:
                assignments = ", ".join(f"{name}=?" for name in fields)
                db.execute(f"UPDATE problems SET {assignments} WHERE problem_id=?",
                           (*fields.values(), problem_id))

    def known_submission_ids(self):
        with self.connection() as db:
            return {row[0] for row in db.execute("SELECT submission_id FROM submissions")}

    def oldest_pending_id(self):
        with self.connection() as db:
            return db.execute("SELECT MIN(submission_id) FROM submissions WHERE verdict IS NULL "
                              "OR verdict IN ('', 'SUBMITTED', 'TESTING')").fetchone()[0]

    def problems(self):
        with self.connection() as db:
            rows = db.execute("""
                SELECT p.*, COUNT(s.submission_id) AS submission_count,
                       MAX(s.submitted_at) AS last_submitted,
                       COALESCE(MAX(s.verdict = 'OK'), 0) AS accepted,
                       (SELECT submission_id FROM submissions newest
                        WHERE newest.problem_id = p.problem_id
                        ORDER BY submitted_at DESC,
                                 CASE WHEN submission_id < 0 THEN -submission_id ELSE submission_id END DESC
                        LIMIT 1) AS last_submission_id
                FROM problems p LEFT JOIN submissions s ON s.problem_id=p.problem_id
                GROUP BY p.problem_id
                ORDER BY COALESCE(MAX(s.submitted_at),
                                  unixepoch(p.imported_date), 0) DESC,
                         CASE WHEN last_submission_id < 0 THEN -last_submission_id ELSE last_submission_id END DESC,
                         p.problem_id
            """).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["tags"] = json.loads(item["tags"])
            item["accepted"] = bool(item["accepted"])
            result.append(item)
        return result

    def problems_needing_metadata_refresh(self):
        """Only retry normal Codeforces problems whose rating or tags are missing."""
        with self.connection() as db:
            rows = db.execute("SELECT problem_id FROM problems WHERE platform='codeforces' AND rating IS NULL").fetchall()
        return [row["problem_id"] for row in rows
                if row["problem_id"].split(":", 1)[-1].split(":", 1)[0].isdigit()
                and int(row["problem_id"].split(":", 1)[-1].split(":", 1)[0]) < 100000]

    def update_problem_metadata(self, records):
        """Fill missing Codeforces rating/tags from current official problemset metadata."""
        if not isinstance(records, list):
            raise ValueError("Invalid Codeforces problem metadata")
        updates = []
        for raw in records:
            if not isinstance(raw, dict):
                raise ValueError("Invalid Codeforces problem metadata")
            contest_id, index = raw.get("contestId"), raw.get("index")
            if type(contest_id) is not int or contest_id <= 0 or not isinstance(index, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", index):
                continue
            rating, tags = raw.get("rating"), raw.get("tags", [])
            if rating is not None and (type(rating) is not int or rating < 0):
                raise ValueError("Invalid Codeforces problem rating")
            if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
                raise ValueError("Invalid Codeforces problem tags")
            updates.append((rating, json.dumps(list(dict.fromkeys(tags))), f"codeforces:{contest_id}:{index.upper()}"))
        changed = 0
        with self.connection() as db:
            for rating, tags, problem_id in updates:
                row = db.execute("SELECT rating,tags FROM problems WHERE problem_id=? AND platform='codeforces' AND rating IS NULL", (problem_id,)).fetchone()
                if not row or (rating is None and tags == "[]"):
                    continue
                db.execute("UPDATE problems SET rating=COALESCE(rating,?), tags=CASE WHEN ?!='[]' THEN ? ELSE tags END WHERE problem_id=?",
                           (rating, tags, tags, problem_id))
                changed += int(rating is not None or tags != "[]" and row["tags"] != tags)
        return changed

    def stats(self):
        with self.connection() as db:
            problems = db.execute("SELECT COUNT(*) FROM problems").fetchone()[0]
            submissions = db.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
            accepted = db.execute(
                "SELECT COUNT(DISTINCT problem_id) FROM submissions WHERE verdict='OK'"
            ).fetchone()[0]
        return {"problems": problems, "accepted_problems": accepted, "recorded_submissions": submissions}

    def linked_code(self, problem_id):
        with self.connection() as db:
            row = db.execute("SELECT code_path FROM problems WHERE problem_id=?", (problem_id,)).fetchone()
        if not row or not row["code_path"]:
            return None
        # Recheck after saving: a file may have disappeared or a link may have changed.
        return self._code_path(row["code_path"])
