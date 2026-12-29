"""Reconcile the offline page and local job receipts without updating either."""
from contextlib import closing
import os
import sqlite3

from . import feedback, jobs, profile_report
from .orders import digest
from .project import local
from .workspace import HOME


def _page(root, expected):
    try:
        page = local(root, HOME+"/index.html").read_text(encoding="utf8")
    except FileNotFoundError:
        return "missing"
    except (OSError, ValueError):
        return "unreadable"
    return "matching" if profile_report.matches(page,expected) else "mismatch"


def _evidence():
    if os.environ.get("DUDU_FEEDBACK") == "off":
        return "disabled", {}
    origin = os.environ.get("DUDU_ORIGIN", "real")
    if origin not in feedback.ORIGINS:
        return "unavailable", {}
    receipts = {}
    try:
        with closing(feedback.connect()) as db:
            for key, version, operation, outcome in db.execute("""
                    SELECT job_key, studio_version, operation, outcome FROM events
                    WHERE origin=? AND surface!='agent' AND job_key IS NOT NULL AND outcome IN ('success','partial')
                    AND operation IN ('plan','make','build','submit','produce','review')""", (origin,)):
                receipts.setdefault((key, version), set()).add(operation)
                if outcome == "partial":
                    receipts[key, version].add("partial")
    except (OSError, ValueError, sqlite3.Error):
        return "unavailable", {}
    return "available", receipts


def _reviews(inventory):
    decisions = {"revise": 0, "approved": 0}
    for job in inventory:
        if job["status"] in decisions:
            decisions[job["status"]] += 1
    revised = {j["id"]: j for j in inventory if j["status"] == "revise"}
    children = {}
    for job in inventory:
        parent = revised.get(job.get("parent"))
        if (parent and job.get("parent_review_sha256") == digest(parent["review"])
                and all(parent[k] == job[k] for k in ("module", "asset", "kind", "scene"))):
            children.setdefault(parent["id"], []).append(job["status"])
    states = [state for jobs in children.values() for state in jobs]
    return dict(**decisions, with_revision=len(children), without_revision=len(revised)-len(children),
                revision_status={state: states.count(state) for state in sorted(set(states))})


def audit(root):
    inventory = list(jobs.inventory(root))
    data = profile_report.snapshot(root, inventory)
    page = _page(root, profile_report.render(data))
    # inventory() starts at order.json and would miss an interrupted plan before it was sealed.
    ids = {item["id"] for item in inventory}
    orphans = sum(p.name not in ids for p in local(root, "Saved/DuDu/jobs").glob("*/"))
    counts = dict(total=len(inventory)+orphans, invalid=data["invalid"]+orphans, failed=0, incomplete=0,
                  legacy=0, checked=0, unverified=0)
    status, receipts = _evidence()
    events = dict(status=status, missing_plan=0, missing_production=0, missing_review=0, partial=0)
    for job in inventory:
        if job["status"] == "invalid":
            continue
        if job["status"] == "incomplete":
            # An unsuccessful make can have a plan on disk but no successful CLI event.
            counts["failed" if job.get("failure") else "incomplete"] += 1
            continue
        if job["studio_version"] == "1.0.0":
            counts["legacy"] += 1
            continue
        key = feedback.job_key(job["id"])
        if status != "available" or not key or not isinstance(job["studio_version"], str):
            counts["unverified"] += 1
            continue
        counts["checked"] += 1
        seen = receipts.get((key, job["studio_version"]), set())
        events["partial"] += "partial" in seen
        events["missing_plan"] += seen.isdisjoint({"plan", "make"})
        if "maker" in job:
            events["missing_production"] += seen.isdisjoint({"make", "produce", "build", "submit"})
        if "review" in job:
            events["missing_review"] += "review" not in seen

    errors = []
    if page != "matching":
        errors.append("report_"+page)
    if data["errors"]:
        errors.append("diagnostics")
    errors.extend("jobs_"+state for state in ("invalid", "failed", "incomplete", "unverified") if counts[state])
    if any(events[k] for k in ("missing_plan", "missing_production", "missing_review")):
        errors.append("collection_gap")
    if events["partial"]:
        errors.append("partial_events")
    return dict(report_status=page, profile_errors=len(data["errors"]), jobs=counts, events=events,
                reviews=_reviews(inventory), errors=errors)
