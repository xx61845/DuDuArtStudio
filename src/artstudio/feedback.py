"""Local tool outcomes only. Never retain requests, paths or exception text."""
from contextlib import closing, suppress
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import time
from uuid import UUID, uuid4

from . import __version__
from .project import check

SURFACES = {"cli", "mcp", "web", "agent", "launcher", "audit"}
OPERATIONS = set("""
    init add-profile use report decisions studio modules doctor research brief preview plan make build
    submit inspect review compare jobs library gallery lesson lessons propose launch sources job
    catalog queue produce audit recover capture pack restore
""".split())
ORIGINS = {"real", "synthetic", "canary", "replay"}
OUTCOMES = {"success", "denied", "partial", "error", "unknown"}
NOTES = {"missing_feature", "manual_conversion", "duplicate_input", "wrong_scope",
         "missing_view", "missing_diagnostic", "wrong_guidance"}
WORKAROUNDS = {"none", "manual_review", "manual_conversion", "manual_search", "retry", "script"}
DENIALS = {
    "draft": ("초안입니다",),
    "workspace": ("게임 프로필이 없습니다", "Use an existing workspace", "--workspace에는", "기존 게임 폴더"),
    "version_mismatch": ("프로젝트 버전 ", "지원되는 버전의 작업"),
    "ambiguous_profile": ("프로필을 지정하세요", "Unknown or duplicate profile:"),
    "scene": ("프로필에 없는 장면",),
    "view": ("장면에 없는 구도",),
    "missing_reference": ("누락되거나 비어 있는 원본", "Git LFS 원본"),
    "missing_input": ("Missing input file", "Missing or empty input:", "Submit an editable source"),
}
REASONS = NOTES | DENIALS.keys() | {
    "ok", "unknown", "validation", "missing_runner", "diagnostics", "report_failed",
    "unhandled", "collection_gap", "production_failed",
}


def _path():
    override = os.environ.get("DUDU_FEEDBACK")
    check(override != "off", "Feedback disabled")
    path = Path(override) if override else (
        Path(os.environ.get("LOCALAPPDATA") or Path.home()/".local"/"share")/"DuDuArtStudio"/"feedback.sqlite3")
    check(path.is_absolute() and not path.drive.startswith("\\\\"), "Use a local absolute feedback database path")
    # A concurrent first open may leave the Windows extended-path prefix on resolve().
    check(Path(str(path.resolve()).removeprefix("\\\\?\\")) == path, "Linked feedback database path")
    return path


def connect():
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=.25)
    db.row_factory = sqlite3.Row
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS events (
            event_id TEXT PRIMARY KEY, intent_id TEXT NOT NULL, created INTEGER NOT NULL,
            origin TEXT NOT NULL, studio_version TEXT NOT NULL, surface TEXT NOT NULL,
            operation TEXT NOT NULL, outcome TEXT NOT NULL, reason TEXT NOT NULL,
            duration_ms INTEGER NOT NULL, workaround TEXT NOT NULL, job_key TEXT)""")
    except Exception:
        db.close()
        raise
    return db


def has_gap(since=0):
    try:
        return Path(str(_path())+".gap").stat().st_mtime >= since
    except FileNotFoundError:
        return False
    except (OSError, ValueError, RuntimeError):
        return True


def job_key(key):
    # Only the random suffix is needed to reconcile receipts. Discard the profile.
    if isinstance(key, str) and re.fullmatch(r"[a-z0-9_-]+-[a-f0-9]{12}", key):
        return hashlib.sha256(key[-12:].encode()).hexdigest()


def _id(value):
    token = uuid4() if value is None else UUID(str(value))
    check(token.version == 4, "Expected a random UUID")
    return token.hex


def intent_id():
    return _id(os.environ.get("DUDU_INTENT"))


def record(surface, operation, outcome, reason="ok", *, duration_ms=0, event_id=None, intent_id=None,
           origin=None, workaround="none", studio_version=__version__, job_id=None):
    """Insert once. The append-only events also serve as the optional sync queue."""
    if os.environ.get("DUDU_FEEDBACK") == "off":
        return False
    if origin is None:
        origin = os.environ.get("DUDU_ORIGIN", "real")
    try:
        if not (surface in SURFACES and operation in OPERATIONS and outcome in OUTCOMES
                and reason in REASONS and origin in ORIGINS and workaround in WORKAROUNDS
                and re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", studio_version)
                and type(duration_ms) is int and 0 <= duration_ms < 2**63):
            return False
        event = (_id(event_id), _id(os.environ.get("DUDU_INTENT") if intent_id is None else intent_id), int(time.time()),
                 origin, studio_version, surface, operation, outcome, reason, duration_ms, workaround,
                 job_key(job_id))
        with closing(connect()) as db, db:
            return bool(db.execute("""INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                                      ON CONFLICT(event_id) DO NOTHING""", event).rowcount)
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError, RuntimeError):
        with suppress(OSError, ValueError, RuntimeError):
            Path(str(_path())+".gap").touch()
        return False


def classify(exc):
    """Map the existing guard messages to stable codes at the observation boundary."""
    if getattr(exc,"dudu_failed_job",None):
        return "error","production_failed"
    if isinstance(exc, ValueError) or type(exc).__name__ == "ToolError":
        text = str(exc)
        if text.endswith("에 project.json이 없습니다."):
            return "denied", "workspace"
        for reason, prefixes in DENIALS.items():
            if text.startswith(prefixes):
                return "denied", reason
        return "denied", "validation"
    if getattr(exc, "status_code", None) in range(400, 500):
        return "denied", "validation"
    return "error", "unhandled"


def result(operation, data):
    if isinstance(data, dict):
        if operation=="audit" and "collection_gap" in data.get("errors",[]):
            return "partial","collection_gap"
        if data.get("status") == "error":
            return "error", "unhandled"
        if "report" in data and not data["report"]:
            return "partial", "report_failed"
        if operation == "report" and not (data.get("report") and isinstance(data.get("errors"), list)):
            return "unknown", "unknown"
        if (data.get("errors") or data.get("diagnostics") or data.get("archive_error")
                or data.get("blender_error") or data.get("status") == "invalid"):
            return "partial", "diagnostics"
    elif operation == "report" or (data is None and operation != "studio"):
        return "unknown", "unknown"
    return "success", "ok"


def observe(surface, operation, fn):
    started = time.monotonic()
    try:
        data = fn()
    except Exception as exc:
        record(surface, operation, *classify(exc), duration_ms=int((time.monotonic()-started)*1000),
               job_id=getattr(exc,"dudu_failed_job",None))
        raise
    key = data.get("id") if isinstance(data, dict) and operation in (
        "plan", "make", "build", "submit", "review", "produce", "capture") else None
    record(surface, operation, *result(operation, data),
           duration_ms=int((time.monotonic()-started)*1000), job_id=key)
    return data


def summary(db):
    # Compare like operations only. Multiple attempts at one intent count once per symptom.
    rows = db.execute("""
        WITH totals AS (
            SELECT origin, studio_version, operation,
                   count(DISTINCT CASE WHEN outcome!='unknown' THEN intent_id END) AS known_intents,
                   count(*) AS events
            FROM events GROUP BY origin, studio_version, operation
        )
        SELECT origin, studio_version, operation, surface, outcome, reason, workaround,
               count(*) AS occurrences, count(DISTINCT intent_id) AS affected_intents,
               known_intents, events AS operation_events, sum(duration_ms) AS duration_ms,
               max(created) AS last_seen
        FROM events JOIN totals USING (origin,studio_version,operation)
        GROUP BY origin, studio_version, operation, surface, outcome, reason, workaround
        ORDER BY last_seen DESC, origin, studio_version, operation, reason""")
    return dict(enabled=True, collection_gap=has_gap(), groups=[dict(r) for r in rows])


def commands(sub):
    sp = sub.add_parser("feedback", help="로컬 사용 결과 조회 또는 우회 작업 기록")
    sp.add_argument("--operation", choices=sorted(OPERATIONS))
    sp.add_argument("--note", choices=sorted(NOTES))
    sp.add_argument("--workaround", choices=sorted(WORKAROUNDS), default="none")


def execute(a):
    if os.environ.get("DUDU_FEEDBACK") == "off":
        return dict(enabled=False)
    if a.note:
        check(a.operation, "Provide --operation with --note")
        check(record("agent", a.operation, "partial", a.note, workaround=a.workaround),
              "Feedback not recorded")
        return dict(enabled=True, recorded=True)
    check(not a.operation and a.workaround == "none", "Provide --note to record feedback")
    with closing(connect()) as db:
        return summary(db)
