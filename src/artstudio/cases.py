"""Project-owned details for explicit reports. Only codes and receipt digests enter SQLite."""
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from . import __version__, feedback, jobs, knowledge, orders, workspace
from .project import check, read, sha


def _game(a):
    start = (getattr(a, "workspace", None) or Path.cwd()).resolve()
    root = workspace.discover(start)
    check(not getattr(a, "workspace", None) or root == start, "--workspace에는 게임 루트를 지정하세요.")
    return root, workspace.readable(root)


def _file(root, name):
    path = workspace.owned(root, name)
    check(path.is_file() and path.stat().st_nlink == 1,
          "현재 게임 안의 일반 파일이 필요합니다.")
    return path


def _job(root, key):
    folder = jobs.job_path(root, key)
    check(workspace.discover(folder) == root, "다른 게임의 작업입니다.")
    return jobs.load_order(folder)


def _context(root, cfg, name, original=None):
    data = read(_file(root, name))
    fields = {"observed", "evidence"}
    if original is None:
        fields.add("expected")
    optional = {"lesson", "proposal"} if original else {"job", "profile"}
    check(isinstance(data, dict) and fields <= data.keys() <= fields | optional
          and all(orders.words(v) and len(v) <= 4000 for v in data.values()), "신고 자료의 항목을 확인하세요.")
    data["evidence_sha256"] = orders.evidence_sha(_file(root, data["evidence"]))
    if original:
        check("proposal" not in data or "lesson" in data, "후보의 원본 교훈 ID를 지정하세요.")
        if "lesson" in data:
            knowledge.verify_links(root, original["profile"], data["lesson"], data.get("proposal"))
    elif "job" in data:
        order = _job(root, data["job"])
        check(data.get("profile", order["module"]) == order["module"], "작업 프로필이 다릅니다.")
        data.update(profile=order["module"], profile_sha256=order["profile_sha256"],
                    brief_sha256=orders.digest(order))
    else:
        profile = orders.selection(root, data.get("profile"))
        data.update(profile=profile["id"], profile_sha256=orders.digest(profile))
    return dict(data, project_id=cfg["project_id"], project_version=cfg["studio_version"])


def _path(root, case, key):
    return f"Saved/DuDu/feedback/{case}/{key}.json"


def _append(db, root, case, state, topic, data, event=None):
    key = case if event else uuid4().hex
    digest = orders.digest(data) if data else None
    with db:
        db.execute("BEGIN IMMEDIATE")
        if event:
            check(feedback._insert(db, event), "Feedback not recorded")
        else:
            last = db.execute("SELECT state,digest FROM case_records WHERE case_id=? ORDER BY rowid DESC LIMIT 1",
                              (case,)).fetchone()
            check(last and tuple(last) != (state, digest), "이미 기록한 재확인입니다.")
        db.execute("INSERT INTO case_records VALUES (?,?,?,?,?,?,?)",
                   (key, case, int(time.time()), __version__, state, topic, digest))
        if data:
            path = workspace.owned(root, _path(root, case, key))
            path.parent.mkdir(parents=True, exist_ok=True)
            # Commit only after the local receipt is durable. Orphans cannot confirm a recheck.
            with path.open("x", encoding="utf8") as output:
                json.dump(data, output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())
    return dict(enabled=True, recorded=True, case_id=case, state=state, has_context=bool(data))


def report(db, a):
    origin = os.environ.get("DUDU_ORIGIN", "real")
    check(origin in feedback.ORIGINS, "Invalid feedback origin")
    case = uuid4().hex
    root = data = None
    if a.context:
        root, cfg = _game(a)
        data = _context(root, cfg, a.context)
    # A pinned runner audits its own job receipts. A report must never count as an execution.
    version = data["project_version"] if data and a.operation not in workspace.PLUGIN_OPERATIONS else __version__
    event = (case, feedback.intent_id(), int(time.time()), origin, version, "agent",
             a.operation, "partial", a.note, 0, a.workaround, None)
    return _append(db, root, case, "reported", a.topic, data, event)


def _status(root, data, profile):
    try:
        match = sha(_file(root, data["evidence"])) == data["evidence_sha256"]
        if "job" in data:
            order = _job(root, data["job"])
            match &= orders.digest(order) == data["brief_sha256"]
        if "lesson" in data:
            knowledge.verify_links(root, profile, data["lesson"], data.get("proposal"))
        return "matching" if match else "changed"
    except (OSError, ValueError, KeyError, TypeError):
        return "unverified"


def history(db, a):
    case = feedback._id(a.case)
    row = db.execute(feedback._CASES+" AND e.event_id=?", (case,)).fetchone()
    check(row is not None, "알 수 없는 신고입니다.")
    result = dict(enabled=True, report=dict(row), history=[])
    if not row["has_context"]:
        check(not a.recheck, "원래 게임을 대조할 수 없는 신고입니다. 근거와 함께 새로 신고하세요.")
        return result
    root, cfg = _game(a)
    check(row["origin"] == os.environ.get("DUDU_ORIGIN", "real"), "신고 출처가 다릅니다.")
    original = None
    for record in db.execute("SELECT * FROM case_records WHERE case_id=? ORDER BY rowid", (case,)):
        path = _path(root, case, feedback._id(record["record_id"]))
        data = read(_file(root, path))
        check(orders.digest(data) == record["digest"] and data["project_id"] == cfg["project_id"],
              "다른 게임이거나 신고 원문이 변경됐습니다.")
        if original is None:
            original = data
        result["history"].append(dict(state=record["state"], created=record["created"],
                                       studio_version=record["studio_version"], context=data,
                                       evidence_status=_status(root, data, original["profile"])))
    if a.recheck:
        check(a.recheck in feedback.RECHECKS, "재확인 결과를 확인하세요.")
        data = _context(root, cfg, a.context, original)
        return _append(db, root, case, a.recheck, None, data)
    return result
