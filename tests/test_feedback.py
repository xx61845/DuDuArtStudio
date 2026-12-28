import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from uuid import uuid4

from artstudio import feedback, orders, workspace
from artstudio.project import read, save


class FeedbackTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = self.root/"local"/"feedback.sqlite3"
        self.enterContext(mock.patch.dict(os.environ, DUDU_FEEDBACK=str(self.path), DUDU_ORIGIN="real"))
        os.environ.pop("DUDU_INTENT", None)
        self.parser = argparse.ArgumentParser()
        feedback.commands(self.parser.add_subparsers())

    def cli(self, *args):
        return feedback.execute(self.parser.parse_args(["feedback", *args]))

    def events(self):
        with closing(feedback.connect()) as db:
            return db.execute("SELECT * FROM events ORDER BY rowid").fetchall()

    def test_before_init_denials_and_result_signals_do_not_store_user_data(self):
        game = self.root/"SecretGame"
        game.mkdir()
        with self.assertRaises(ValueError):
            feedback.observe("cli", "doctor", lambda: workspace.discover(game))
        self.assertEqual(list(game.iterdir()), [])
        path = workspace.initialize(game, "SecretGame", "PrivateMain")
        with self.assertRaises(ValueError):
            feedback.observe("mcp", "brief", lambda: orders.brief(game, "SecretAsset"))
        data = read(path)
        data.update(draft=False, direction="sample", rights="test", must=["a"], reject=["b"])
        data["scenes"]["default"]["ref"] = "SecretFile"
        save(path, data)
        for args in (dict(scene="SecretScene"), dict(view="SecretView"), {}):
            with self.assertRaises(ValueError):
                feedback.observe("cli", "plan", lambda: orders.brief(game, "SecretAsset", **args))
        key = "privatemain-a123456789ab"
        job = dict(id=key, note="SecretText", report="SecretPath")
        self.assertIs(feedback.observe("web", "plan", lambda: job), job)
        feedback.observe("cli", "report", lambda: dict(report="SecretPath", errors=["SecretText"]))
        feedback.observe("cli", "report", lambda: {})
        with self.assertRaisesRegex(RuntimeError, "SecretError"):
            feedback.observe("cli", "build", lambda: self.fail_build())
        rows = self.events()
        self.assertEqual([row["reason"] for row in rows], [
            "workspace", "draft", "scene", "view", "missing_reference", "ok", "diagnostics", "unknown", "unhandled"])
        self.assertEqual([row["outcome"] for row in rows], ["denied"]*5 + ["success", "partial", "unknown", "error"])
        self.assertEqual(rows[5]["job_key"], feedback.job_key(key))
        self.assertTrue(rows[5]["job_key"])
        db = self.path.read_bytes().lower()
        for private in (b"secret", b"privatemain", b"a123456789ab"):
            self.assertNotIn(private, db)

    @staticmethod
    def fail_build():
        raise RuntimeError("SecretError")

    def test_retry_replay_and_missing_signal_denominators(self):
        event = uuid4()
        os.environ["DUDU_INTENT"] = str(uuid4())
        intent = feedback.intent_id()
        for _ in range(2):
            feedback.record("cli", "report", "partial", "diagnostics", event_id=event, duration_ms=25)
        feedback.record("cli", "report", "partial", "diagnostics", duration_ms=20)
        self.cli("--operation", "report", "--note", "missing_diagnostic", "--workaround", "manual_review")
        os.environ.pop("DUDU_INTENT")
        feedback.record("cli", "report", "success")
        feedback.record("cli", "report", "unknown", "unknown")
        for source in ("replay", "canary", "synthetic"):
            feedback.record("cli", "report", "partial", "diagnostics", origin=source)
        feedback.record("launcher", "report", "partial", "diagnostics", studio_version="0.1.0")
        groups = self.cli()["groups"]
        self.assertEqual(len(groups), 8)
        group = next(g for g in groups if (g["origin"], g["surface"], g["reason"]) == ("real", "cli", "diagnostics"))
        self.assertEqual((group["known_intents"], group["affected_intents"], group["occurrences"],
                          group["operation_events"], group["duration_ms"]), (2, 1, 2, 5, 45))
        rows = self.events()
        self.assertEqual(len(rows), 9)
        self.assertEqual([row["intent_id"] for row in rows[:3]], [intent]*3)
        self.assertEqual(rows[2]["workaround"], "manual_review")
        self.assertEqual(len({row["event_id"] for row in rows}), 9)

    def test_disabled_unknown_and_locked_never_change_call_result(self):
        with mock.patch.dict(os.environ, DUDU_FEEDBACK="off"):
            self.assertEqual(self.cli(), dict(enabled=False))
            self.assertEqual(feedback.observe("cli", "jobs", lambda: []), [])
            with self.assertRaises(ValueError):
                feedback.connect()
        self.assertFalse(self.path.parent.exists())
        for key in ("operation", "reason", "surface", "origin", "outcome", "workaround", "studio_version"):
            fields = dict(operation="plan", surface="cli", outcome="success", reason="ok")
            fields[key] = "Secret"
            self.assertFalse(feedback.record(**fields))
        self.assertFalse(self.path.exists())
        self.assertFalse(feedback.has_gap())
        with closing(feedback.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(feedback.observe("cli", "jobs", lambda: []), [])
        self.assertTrue(self.cli()["collection_gap"])
        self.assertEqual(self.events(), [])

    def test_separate_sessions_are_durable(self):
        with ThreadPoolExecutor(4) as pool:
            self.assertTrue(all(pool.map(lambda _: feedback.record("cli", "plan", "success"), range(16))))
        self.assertEqual(self.cli()["groups"][0]["known_intents"], 16)
