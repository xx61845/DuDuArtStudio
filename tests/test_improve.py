from contextlib import closing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from uuid import uuid4

from artstudio import dudu, feedback, improve, probes, workspace
from artstudio.project import read, save


class ImprovementTests(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.file=self.root/"events.sqlite3"
        self.enterContext(mock.patch.dict(os.environ,DUDU_FEEDBACK=str(self.file),DUDU_ORIGIN="real"))
        self.parser=dudu.parser()
        self.db=self.enterContext(closing(feedback.connect()))

    def cli(self,*args):
        return dudu.execute(self.parser.parse_args(args))

    def worker(self,*args):
        return self.cli("improve",*args)

    def blocked(self,reason="draft",operation="brief",new=True):
        if new:
            os.environ["DUDU_INTENT"]=uuid4().hex
        self.assertTrue(feedback.record("cli",operation,"denied",reason))
        return improve.guidance(operation,reason,background=False)

    def test_observe_propose_verify_new_intents_and_rollback(self):
        self.assertFalse(self.blocked())
        self.assertEqual(self.worker("--run")["result"],"off")
        self.worker("--mode","auto")
        self.assertEqual(self.blocked()["improvement_pending"]["reason"],"draft")
        wrong=self.worker("--reason","draft","--suggest","profiles")
        self.assertEqual(wrong["result"],"wrong_action")
        self.assertEqual(wrong["strategy"]["agent_first_pass"],0)
        self.assertEqual(wrong["strategy"]["local_first_pass"],1)
        with self.assertRaises(ValueError):
            self.worker("--reason","draft","--suggest","profiles")
        state=self.worker("--reason","draft","--suggest","preview")
        self.assertEqual(state["result"],"verified")
        self.assertEqual(state["strategy"]["distinct_cases"],1)
        self.assertEqual(self.worker("--run")["result"],"idle")
        self.assertFalse(self.blocked(new=False))
        self.assertEqual(self.blocked()["guidance"]["code"],"preview")
        self.assertTrue(self.blocked(new=False))
        feedback.record("cli","brief","success")
        effect,=self.worker()["effects"]
        self.assertEqual(effect,dict(reason="draft",shown=1,repeated=1,subsequent_success=1))
        self.cli("feedback","--operation","brief","--note","wrong_guidance")
        self.assertFalse(self.blocked())
        self.assertEqual(self.worker()["trials"][-1]["state"],"rolled_back")
        self.assertEqual(self.worker("--run")["result"],"idle")

    def test_lease_shadow_tampering_and_gaps(self):
        self.worker("--mode","shadow")
        self.blocked("view")
        with self.db:
            self.db.execute("UPDATE policy SET owner='other',expires=9999999999")
        self.assertEqual(self.worker("--run")["result"],"busy")
        with self.db:
            self.db.execute("UPDATE policy SET expires=1")
        state=self.worker("--run")
        self.assertEqual(state["trials"][0]["state"],"shadow")
        self.assertFalse(self.blocked("view"))
        self.worker("--mode","auto")
        self.assertEqual(self.blocked("view")["guidance"]["code"],"views")
        with self.db:
            self.db.execute("UPDATE trials SET action='scenes'")
        self.assertFalse(self.blocked("view"))
        self.assertEqual(self.worker()["trials"][0]["state"],"integrity_failed")
        self.blocked("scene")
        self.assertEqual(self.worker("--run")["result"],"verified")
        feedback.record("cli","audit","partial","collection_gap")
        self.assertFalse(self.blocked("scene"))
        self.assertEqual(self.worker()["mode"],"off")
        self.assertEqual(self.worker()["trials"][-1]["state"],"collection_gap")

    def test_untrusted_inputs_and_ambiguous_scope(self):
        self.worker("--mode","auto")
        for origin in ("replay","synthetic","canary"):
            feedback.record("cli","brief","denied","draft",origin=origin)
        feedback.record("cli","brief","denied","draft",studio_version="1.0.0")
        self.assertFalse(self.blocked("missing_reference","submit"))
        self.assertEqual(self.worker()["pending"],[])
        self.blocked("scene")
        with mock.patch.object(probes,"verify",side_effect=RuntimeError("private")):
            self.assertEqual(self.worker("--run")["result"],"evaluator_error")
        self.assertEqual(self.worker("--run")["result"],"idle")
        self.assertNotIn(b"private",self.file.read_bytes())
        with mock.patch.dict(os.environ,DUDU_FEEDBACK="off"):
            self.assertFalse(improve.guidance("brief","draft"))
            self.assertEqual(self.cli("feedback"),{"enabled":False})

    def test_research_and_compatible_read_only_preview(self):
        game=self.root/"Game"
        game.mkdir()
        path=workspace.initialize(game,"Game","Main")
        ref=dict(title="original-test-phrase",url="https://example.org/",lesson="practice")
        save(path,dict(read(path),references=[ref,dict(ref,kinds=["radio"])]))
        ws=["--workspace",str(game)]
        args=ws+["research",ref["title"]]
        self.assertEqual(self.cli(*args),self.cli(*args,"--profile","Main"))
        self.assertEqual(self.cli(*args,"--kind","ui"),[ref])
        self.assertEqual(self.cli(*args,"--shared-only"),[])
        workspace.initialize(game,None,"Other")
        cfg=game/workspace.HOME/"project.json"
        save(cfg,dict(read(cfg),default_profile=None,studio_version="1.0.0"))
        before={f:f.read_bytes() for f in game.rglob("*") if f.is_file()}
        with self.assertRaises(ValueError):
            self.cli(*args)
        self.assertEqual(len(self.cli(*args,"--profile","Main")),2)
        b=self.cli(*ws,"brief","Box","--profile","Main","--preview")
        self.assertTrue(b["preview"])
        self.assertNotIn("brief_sha256",b)
        self.assertEqual(b["project_version"],"1.0.0")
        for cmd in (["plan","Box"],["brief","Box"],["report"],["audit"]):
            with self.assertRaises(ValueError):
                self.cli(*ws,*cmd)
        self.assertEqual(before,{f:f.read_bytes() for f in game.rglob("*") if f.is_file()})

    def test_post_start_failure_and_failed_report(self):
        game=self.root/"Game"
        game.mkdir()
        data=workspace.template("Main")
        data.update(draft=False,direction="neutral",rights="local",must=["readable"],reject=["blur"])
        workspace.initialize(game,"Game","Main",data=data)
        (game/workspace.HOME/"index.html").write_text("mine")
        ws=["--workspace",str(game)]
        plan=feedback.observe("cli","plan",lambda:self.cli(*ws,"plan","Marker"))
        self.assertIsNone(plan["report"])
        for started in (False,True):
            if started:
                (game/"model.txt").write_text("source")
            with self.assertRaises(ValueError):
                feedback.observe("cli","submit",lambda:self.cli(*ws,"submit",plan["id"],"--maker","test",
                    "--source","model.txt","--rights","local","--evidence","missing.png"))
        records=self.db.execute("SELECT outcome,reason FROM events ORDER BY rowid").fetchall()
        self.assertEqual([tuple(r) for r in records],[("partial","report_failed"),("denied","missing_input"),
                                                     ("error","production_failed")])
