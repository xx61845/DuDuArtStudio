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


def _mark_gap():
    with suppress(OSError, ValueError, RuntimeError):
        Path(str(_path())+".gap").touch()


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
            return _insert(db, event)
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError, RuntimeError):
        _mark_gap()
        return False


def _insert(db, event):
    return bool(db.execute("""INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                              ON CONFLICT(event_id) DO NOTHING""", event).rowcount)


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
    executions = db.execute("""
        SELECT origin,studio_version,count(*) AS attempts,count(DISTINCT intent_id) AS intents,
               sum(outcome='success') AS success,sum(outcome='denied') AS denied,
               sum(outcome='partial') AS partial,sum(outcome='error') AS error,
               sum(outcome='unknown') AS unknown,sum(duration_ms) AS duration_ms
        FROM events WHERE surface!='agent' GROUP BY origin,studio_version ORDER BY origin,studio_version""")
    return dict(enabled=True, collection_gap=has_gap(), executions=[dict(r) for r in executions],
                reports=reports(db), groups=[dict(r) for r in rows])


TOPICS = ("profile_rules", "view_conditions", "reference_scope", "source_authority", "usage_rights",
          "input_compatibility", "comparison_conditions", "implementation_cost", "other")
RECHECKS = ("resolved", "persists", "inconclusive")


def _records(db):
    # Older runners insert all 12 event columns positionally. Keep extensions separate.
    db.execute("""CREATE TABLE IF NOT EXISTS case_records (
        record_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, created INTEGER NOT NULL,
        studio_version TEXT NOT NULL, state TEXT NOT NULL, topic TEXT, digest TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS case_order ON case_records(case_id)")


_CASES = """
    SELECT e.event_id AS case_id, e.intent_id, e.origin, e.studio_version, e.operation, e.reason,
           e.workaround, e.created, first.topic, first.digest IS NOT NULL AS has_context,
           coalesce(last.state,'reported') AS state, coalesce(last.created,e.created) AS updated
    FROM events e
    LEFT JOIN case_records first ON first.record_id=e.event_id
    LEFT JOIN case_records last ON last.rowid=(
        SELECT max(rowid) FROM case_records WHERE case_id=e.event_id)
    WHERE e.surface='agent'"""


def reports(db):
    _records(db)
    return [dict(r) for r in db.execute(f"""
        SELECT origin, studio_version, operation, reason, topic, workaround,
               count(*) AS reports, count(DISTINCT intent_id) AS affected_intents,
               count(DISTINCT CASE WHEN state!='resolved' THEN intent_id END) AS open_intents,
               sum(state='reported') AS reported, sum(state='persists') AS persists,
               sum(state='inconclusive') AS inconclusive, sum(state='resolved') AS resolved,
               sum(has_context) AS with_context, max(updated) AS last_update
        FROM ({_CASES}) GROUP BY origin,studio_version,operation,reason,topic,workaround
        ORDER BY open_intents DESC, last_update DESC""")]


def commands(sub, *, once="store"):
    sp = sub.add_parser("feedback", allow_abbrev=False, help="로컬 사용 결과 조회 또는 우회 작업 기록")
    group = sp.add_mutually_exclusive_group()
    group.add_argument("--note", action=once, choices=sorted(NOTES))
    group.add_argument("--cases", action="store_true", help="원문 없는 신고 목록")
    group.add_argument("--case", action=once, metavar="ID", help="게임 안에서 신고 원문과 재확인 이력 대조")
    sp.add_argument("--operation", action=once, choices=sorted(OPERATIONS))
    sp.add_argument("--workaround", action=once, choices=sorted(WORKAROUNDS))
    sp.add_argument("--topic", action=once, choices=TOPICS, help="미리보기나 검색에서 부족했던 항목")
    sp.add_argument("--context", action=once, help="게임 안의 신고 또는 재확인 JSON 상대 경로")
    sp.add_argument("--recheck", action=once, choices=RECHECKS, help="--case와 --context로 재확인 결과 추가")


def execute(a):
    if os.environ.get("DUDU_FEEDBACK") == "off":
        return dict(enabled=False)
    try:
        return _execute(a)
    except sqlite3.Error:
        if a.note or a.recheck:
            _mark_gap()
        raise


def _execute(a):
    a.workaround = a.workaround or "none"
    check(a.note or (a.operation is None and a.topic is None and a.workaround == "none"),
          "Provide --note to record feedback")
    check(a.recheck is None or (a.case and a.context), "재확인에는 --case와 --context가 필요합니다.")
    check(a.context is None or (a.context and (a.note or a.recheck)), "신고 또는 재확인 자료를 확인하세요.")
    with closing(connect()) as db:
        if not (a.note or a.cases or a.case is not None):
            return summary(db)
        _records(db)
        if a.cases:
            return dict(enabled=True, cases=[dict(r) for r in db.execute(_CASES+" ORDER BY e.rowid DESC")])
        from . import cases
        if a.note:
            check(a.operation in OPERATIONS and a.note in NOTES and a.workaround in WORKAROUNDS
                  and (a.topic is None or a.topic in TOPICS), "Provide --operation with --note")
            return cases.report(db, a)
        return cases.history(db, a)
