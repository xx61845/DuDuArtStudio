import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from artstudio import __version__, feedback, jobs, orders, profile_report, workspace
from artstudio.audit import audit
from artstudio.project import read, save


class AuditTests(TestCase):
    def setUp(self):
        temp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ, DUDU_FEEDBACK=str(temp/"events.db"),
                                          DUDU_ORIGIN="synthetic"))
        os.environ.pop("DUDU_INTENT", None)
        self.root = temp/"PrivateGame"
        self.root.mkdir()
        data = workspace.template("Main")
        data.update(draft=False, direction="PrivateDirection", rights="test", must=["a"], reject=["b"])
        self.profile = workspace.initialize(self.root, "PrivateGame", "Main", data=data)
        self.cfg = self.profile.parent.parent/"project.json"

    def check(self):
        def files():
            return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.rglob("*") if p.is_file()}
        before = files()
        result = audit(self.root)
        self.assertEqual(files(), before)
        self.assertNotIn("Private", str(result))
        return result

    def test_silent_edits_and_staleness_without_error_count_change(self):
        self.assertEqual(self.check()["report_status"], "missing")
        page = profile_report.publish(self.root)
        self.assertFalse(self.check()["errors"])
        old = page.read_text(encoding="utf8")
        for src, dest in (("PrivateDirection", "Tampered"), ("</title>", "Tampered</title>"),
                          ("<time>", "<time><script></script>")):
            page.write_text(old.replace(src, dest), encoding="utf8")
            result = self.check()
            self.assertEqual(result["profile_errors"], 0)
            self.assertEqual(result["errors"], ["report_mismatch"])
        page.write_bytes(b"\xff")
        self.assertEqual(self.check()["report_status"], "unreadable")
        page.write_text(old, encoding="utf8")
        save(self.profile, dict(read(self.profile), direction="Changed"))
        self.assertEqual(self.check()["report_status"], "mismatch")
        profile_report.publish(self.root)
        self.assertFalse(self.check()["errors"])

    def test_verified_job_gaps_partial_and_recovery(self):
        key = jobs.plan(self.root, orders.brief(self.root, "PrivateAsset", kind="ui"))["id"]
        for name in ("source.svg", "preview.txt"):
            (self.root/name).write_text("test")
        jobs.produce(self.root, key, source="source.svg", evidence=["preview.txt"],
                     maker="fixture", rights="fixture", manual=True)
        jobs.review(self.root, key, "revise", "fixture", "fixture")
        profile_report.publish(self.root)
        feedback.record("cli", "make", "success", job_id=key, origin="replay")
        feedback.record("cli", "plan", "success", job_id=key, studio_version="0.1.0")
        feedback.record("cli", "review", "denied", "validation", job_id=key)
        report = self.check()
        self.assertEqual(report["errors"], ["collection_gap"])
        self.assertEqual(report["events"], dict(status="available", missing_plan=1, missing_production=1,
                                                missing_review=1, partial=0))
        feedback.record("cli", "plan", "success", job_id=key)
        feedback.record("web", "produce", "success", job_id=key)
        feedback.record("web", "review", "success", job_id=key)
        self.assertFalse(self.check()["errors"])
        with mock.patch.dict(os.environ, DUDU_FEEDBACK="off"):
            report = self.check()
            self.assertEqual(report["jobs"]["unverified"], 1)
            self.assertNotIn("collection_gap", report["errors"])
        second = jobs.plan(self.root, orders.brief(self.root, "PrivateAsset"))["id"]
        feedback.record("cli", "plan", "partial", "report_failed", job_id=second)
        profile_report.publish(self.root)
        self.assertEqual(self.check()["errors"], ["partial_events"])
        (jobs.job_path(self.root, key)/"inputs"/"source.svg").write_text("modified")
        self.assertEqual(self.check()["jobs"]["invalid"], 1)

    def test_only_a_child_issued_against_the_review_is_a_followup(self):
        key = jobs.plan(self.root, orders.brief(self.root, "PrivateAsset", kind="ui"))["id"]
        for name in ("source.svg", "preview.txt"):
            (self.root/name).write_text("test")
        jobs.produce(self.root, key, source="source.svg", evidence=["preview.txt"],
                     maker="fixture", rights="fixture", manual=True)

        def child(**link):
            order = orders.brief(self.root, "PrivateAsset", **link)
            return jobs.plan(self.root, order, expect=orders.digest(order))["id"]

        child(parent=key)
        jobs.review(self.root, key, "revise", "fixture", "fixture")
        child(based_on=key)
        self.assertEqual(self.check()["reviews"]["without_revision"], 1)
        child(parent=key)
        self.assertEqual(self.check()["reviews"], dict(approved=0, revise=1, with_revision=1,
                                                       without_revision=0, revision_status={"planned": 1}))

    def test_pretelemetry_and_unsuccessful_plans(self):
        with mock.patch.object(workspace, "__version__", "1.0.0"), mock.patch.object(orders, "__version__", "1.0.0"), \
                mock.patch.object(jobs, "__version__", "1.0.0"):
            save(self.cfg, dict(read(self.cfg), studio_version="1.0.0"))
            jobs.plan(self.root, orders.brief(self.root, "Legacy"))
        save(self.cfg, dict(read(self.cfg), studio_version=__version__))
        key = jobs.plan(self.root, orders.brief(self.root, "Example"))["id"]
        folder = jobs.job_path(self.root, key)
        (folder/"started.txt").touch()
        (folder.parent/"PrivateInterrupted").mkdir()
        profile_report.publish(self.root)
        report = self.check()
        self.assertEqual(report["jobs"], dict(total=3, invalid=1, incomplete=1, failed=0, legacy=1,
                                              checked=0, unverified=0))
        save(folder/"failure.json", dict(reason="PrivateFailure", time=jobs.now()))
        profile_report.publish(self.root)
        report = self.check()
        self.assertEqual(report["jobs"]["failed"], 1)
        self.assertNotIn("collection_gap", report["errors"])
