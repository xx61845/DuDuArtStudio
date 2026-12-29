from contextlib import closing, redirect_stderr
from io import StringIO
import os
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from uuid import uuid4

from artstudio import __version__, dudu, feedback, jobs, orders, workspace
from artstudio.project import read, save


class CaseTests(TestCase):
    def setUp(self):
        temp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.db = temp / "test.db"
        self.enterContext(mock.patch.dict(os.environ, DUDU_FEEDBACK=str(self.db),
                                          DUDU_ORIGIN="synthetic", DUDU_INTENT=uuid4().hex))
        self.root = temp / "Game"
        self.root.mkdir()
        p = workspace.template("PrivateMain")
        p.update(draft=False, direction="test", rights="test", must=["a"], reject=["b"])
        self.profile = workspace.initialize(self.root, "PrivateGame", p["id"], data=p)
        self.parser = dudu.parser()
        self.proof = self.root / "PrivateProof.txt"
        self.proof.write_text("PrivateExample")
        self.context = dict(expected="PrivateExpected", observed="PrivateObserved", evidence=self.proof.name)
        save(self.root/"initial.json", self.context)
        save(self.root/"next.json", dict(observed="PrivateRecheck", evidence=self.proof.name))
        self.report = ("feedback", "--note", "missing_diagnostic", "--operation", "research",
                       "--workaround", "manual_search", "--topic", "source_authority", "--context", "initial.json")

    def run_cmd(self, *argv):
        return dudu.execute(self.parser.parse_args(["--workspace", str(self.root), *argv]))

    def test_independent_cases_history_and_no_implicit_resolution(self):
        first, second = [self.run_cmd(*self.report)["case_id"] for _ in range(2)]
        self.assertNotEqual(first, second)
        self.assertTrue(feedback.record("cli", "research", "success"))
        case = ("feedback", "--case", first)
        self.assertEqual("reported", self.run_cmd(*case)["report"]["state"])
        os.environ["DUDU_INTENT"] = uuid4().hex
        self.run_cmd(*self.report)
        for result in ("persists", "inconclusive", "resolved"):
            args = (*case, "--recheck", result, "--context", "next.json")
            self.run_cmd(*args)
            with self.assertRaises(ValueError):
                self.run_cmd(*args)
        history = self.run_cmd(*case)["history"]
        self.assertEqual([r["state"] for r in history], ["reported", "persists", "inconclusive", "resolved"])
        self.assertEqual(history[0]["context"]["expected"], "PrivateExpected")
        summary = self.run_cmd("feedback")
        self.assertEqual(summary["executions"][0]["attempts"], 1)
        row, = summary["reports"]
        self.assertEqual((row["reports"], row["affected_intents"], row["open_intents"], row["resolved"]),
                         (3, 2, 2, 1))
        self.assertEqual(len(self.run_cmd("feedback", "--cases")["cases"]), 3)
        self.assertEqual(self.run_cmd("improve")["development_review"], [])
        self.assertNotIn("Private", str(summary) + str(self.run_cmd("feedback", "--cases")))
        self.assertNotIn(b"private", self.db.read_bytes().lower())
        self.proof.write_text("edited")
        self.assertEqual(self.run_cmd(*case)["history"][-1]["evidence_status"], "changed")
        self.proof.unlink()
        self.assertEqual(self.run_cmd(*case)["history"][0]["evidence_status"], "unverified")

    def test_verified_lesson_proposal_after_profile_change(self):
        job = jobs.plan(self.root, orders.brief(self.root, "Sample"))["id"]
        save(self.root/"initial.json", dict(self.context, job=job))
        key = self.run_cmd(*self.report)["case_id"]
        lesson = self.run_cmd("lesson", "--category", "art", "--condition", "night",
                              "--observation", "contrast", "--action", "compare", "--result", "visible",
                              "--exception", "day", "--author", "fixture", "--evidence", self.proof.name)
        proposal = self.run_cmd("propose", "--lesson", lesson["id"], "--rule", "lighting-check",
                                "--department", "lighting", "--kind", "prop", "--exclude", "ui",
                                "--condition", "night", "--method", "compare", "--exception", "day",
                                "--proof", "fixture")
        args = ("feedback", "--case", key, "--recheck", "persists", "--context", "next.json")
        links = dict(read(self.root/"next.json"), lesson=lesson["id"])
        save(self.root/"next.json", dict(links, proposal=uuid4().hex))
        with self.assertRaises(ValueError):
            self.run_cmd(*args)
        save(self.root/"next.json", dict(links, proposal=proposal["proposal_id"]))
        workspace.initialize(self.root, None, "Other")
        self.run_cmd("use", "Other")
        self.profile.parent.rename(self.root/"former")
        self.run_cmd(*args)
        case = ("feedback", "--case", key)
        history = self.run_cmd(*case)["history"]
        self.assertEqual(history[0]["context"]["profile"], "PrivateMain")
        self.assertEqual(history[1]["evidence_status"], "matching")
        Path(proposal["path"]).write_text("{}")
        self.assertEqual(self.run_cmd(*case)["history"][1]["evidence_status"], "unverified")

    def test_bad_scope_invalid_context_and_disabled(self):
        with mock.patch.dict(os.environ, DUDU_FEEDBACK="off"):
            self.assertEqual(self.run_cmd(*self.report), {"enabled": False})
        self.assertFalse(self.db.exists())
        for value in (dict(self.context, evidence="../outside"), dict(self.context, expected=" "),
                      dict(self.context, extra="not accepted"), dict(self.context, job="invalid")):
            save(self.root/"initial.json", value)
            with self.assertRaises(ValueError):
                self.run_cmd(*self.report)
        self.assertFalse((self.root/"Saved").exists())
        self.assertEqual(self.run_cmd("feedback")["reports"], [])
        save(self.root/"initial.json", self.context)
        key = self.run_cmd(*self.report)["case_id"]
        args = ("feedback", "--case", key, "--recheck", "resolved", "--context", "next.json")
        with mock.patch.dict(os.environ, DUDU_ORIGIN="replay"), self.assertRaises(ValueError):
            self.run_cmd(*args)
        cfg = self.root/workspace.HOME/"project.json"
        original = read(cfg)
        save(cfg, dict(original, project_id="Elsewhere"))
        with self.assertRaises(ValueError):
            self.run_cmd(*args)
        save(cfg, original)
        save(self.root/f"Saved/DuDu/feedback/{key}/{key}.json", {})
        with self.assertRaises(ValueError):
            self.run_cmd(*args)
        self.assertEqual(self.run_cmd("feedback")["reports"][0]["reported"], 1)

    def test_agent_note_cannot_replace_an_execution_or_mix_pinned_versions(self):
        job = jobs.plan(self.root, orders.brief(self.root, "Sample"))["id"]
        save(self.root/"initial.json", dict(self.context, job=job))
        report = list(self.report)
        report[report.index("research")] = "plan"
        self.run_cmd(*report)
        self.assertEqual(self.run_cmd("audit")["events"]["missing_plan"], 1)
        cfg = self.root/workspace.HOME/"project.json"
        save(cfg, dict(read(cfg), studio_version="2.0.0"))
        self.run_cmd(*report)
        self.run_cmd(*self.report)
        rows = self.run_cmd("feedback")["reports"]
        self.assertEqual({(r["operation"], r["studio_version"]) for r in rows},
                         {("plan", "2.0.0"), ("plan", __version__), ("research", __version__)})
        (jobs.job_path(self.root, job)/"project.godot").touch()
        with self.assertRaises(ValueError):
            self.run_cmd(*report)

    def test_cross_game_write_duplicate_flags_and_collection_gap(self):
        saved = self.root/"Saved"
        saved.mkdir()
        (saved/"project.godot").touch()
        with self.assertRaises(ValueError):
            self.run_cmd(*self.report)
        self.assertFalse((saved/"DuDu").exists())
        self.assertFalse(self.run_cmd("feedback")["reports"])
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            self.run_cmd("feedback", "--case", uuid4().hex, "--case", uuid4().hex)
        with closing(feedback.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            with self.assertRaises(sqlite3.OperationalError):
                self.run_cmd("feedback", "--operation", "brief", "--note", "wrong_guidance")
        self.assertTrue(feedback.has_gap())

    def test_old_events_and_review_queue_in_an_isolated_db(self):
        event = uuid4().hex
        with mock.patch.dict(os.environ, DUDU_ORIGIN="real"):
            feedback.record("agent", "preview", "partial", "missing_feature", workaround="manual_review",
                            event_id=event, studio_version="1.1.0")
            self.run_cmd(*self.report)
            old = self.run_cmd("feedback", "--case", event)
            self.assertFalse(old["report"]["has_context"])
            with self.assertRaises(ValueError):
                self.run_cmd("feedback", "--case", event, "--recheck", "resolved", "--context", "next.json")
            status = self.run_cmd("improve")
            self.assertEqual(len(status["development_review"]), 2)
            self.assertEqual((status["pending"], status["trials"]), ([], []))
