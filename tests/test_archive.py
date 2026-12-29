from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from PIL import Image

from artstudio import archive, jobs, orders, workspace
from artstudio.project import read, save, sha


class ArchiveTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict("os.environ", DUDU_FEEDBACK=str(root/"local.db"), DUDU_ORIGIN="synthetic"))
        self.game = root/"game"
        self.other = root/"other"
        self.game.mkdir()
        self.other.mkdir()
        profile = workspace.template("Main")
        profile.update(draft=False, rights="fixture", direction="contrast", must=["clear"], reject=["noise"])
        profile["scenes"]["default"]["ref"] = "reference.txt"
        workspace.initialize(self.game, "Gallery", "Main", data=profile)
        self.profile = workspace.initialize(self.other, "Gallery", "Main", data=profile)
        for name in ("reference.txt", "source.svg", "sample.txt"):
            (self.game/name).write_text(name)
        self.key = jobs.plan(self.game, orders.brief(self.game, "Plate", kind="ui"))["id"]
        jobs.produce(self.game, self.key, source="source.svg", evidence=["sample.txt"],
                     manual=True, maker="fixture", rights="local only")

    def transfer(self, **opts):
        result = archive.pack(self.game, self.key, **opts)
        folder = self.other/result["package"]
        shutil.copytree(self.game/result["package"], folder)
        return result, folder

    def test_selective_restore_and_review_separation(self):
        jobs.review(self.game, self.key, "revise", "fixture", "check scale")
        source = jobs.inspect(self.game,self.key)["source_sha256"]
        Image.new("RGB",(8,8),"green").save(self.game/"back.png")
        labels = {"back.png":dict(role="photo", view="back", environment="day", state="idle")}
        jobs.capture(self.game,self.key,source_sha256=source,evidence=["back.png"],labels=labels,
                     maker="fixture",rights="local")
        partial, folder = self.transfer()
        self.assertFalse(partial["complete"])
        self.assertTrue(partial["review_verified"])
        self.assertFalse((folder/"references/reference.txt").exists())
        self.assertEqual(partial["omitted_inputs"], {"reference.txt":sha(self.game/"reference.txt")})
        full, folder = self.transfer(include=["reference.txt"])
        save(self.profile, dict(read(self.profile),direction="detail"))
        restored = archive.restore(self.other, full["package"])
        self.assertTrue(restored["complete"])
        self.assertTrue(restored["integrity"])
        self.assertTrue(restored["review_verified"])
        self.assertFalse(restored["historical_reference"])
        self.assertFalse(restored["engine_approved"])
        self.assertEqual(restored["current"]["profile"], "changed")
        self.assertEqual(restored["current"]["inputs"], {"reference.txt":"unavailable"})
        self.assertEqual(restored["feedback"]["local_events"], [])
        copy = self.other/restored["restored"]
        job = jobs.job_path(copy, self.key)
        self.assertEqual(read(job/"review.json")["decision"],"revise")
        self.assertEqual(restored["capture_count"],1)
        self.assertEqual(sha(next(job.glob("captures/*/back.png"))),sha(self.game/"back.png"))
        with self.assertRaises(ValueError):
            workspace.discover(copy)
        self.assertEqual(list(jobs.inventory(self.other)), [])
        self.assertEqual(jobs.decisions(self.other,"Main"), [])
        for fn, args in ((archive.restore, (self.other,full["package"])),(archive.pack,(self.game,self.key))):
            with self.assertRaises(ValueError):
                fn(*args)

    def test_preexisting_synthetic_decision_is_not_portable_authority(self):
        # Fixture data only. No approval action.
        job = jobs.job_path(self.game, self.key)
        proof = read(job/"result.json")
        decision = dict(decision="approved", reviewer="synthetic-fixture", note="unit test",
                        scope="studio art reference", time="2020-01-01", result=sha(job/"result.json"))
        save(job/"review.json", decision)
        note = dict(project_id="Gallery", profile="Main", job=self.key, scene="default", asset="Plate",
                    kind="ui", review=decision, rights=proof["rights"], brief=proof["brief"],
                    source=proof["source"],source_sha256=proof["files"][proof["source"]])
        save(self.game/workspace.HOME/"Main/Reviews"/(self.key+".json"),note)
        packed, _ = self.transfer()
        self.assertTrue(packed["historical_reference"])
        restored = archive.restore(self.other, packed["package"])
        self.assertTrue(restored["review_verified"])
        self.assertFalse(restored["historical_reference"])
        self.assertFalse(jobs.library(self.other, "Main"))
        self.assertFalse((self.other/restored["restored"]/workspace.HOME/"project.json").exists())

    def test_invalid_inputs_and_rights_summary(self):
        for refs in (["source.svg"], ["reference.txt"]*2):
            with self.assertRaises(ValueError):
                archive.pack(self.game,self.key,include=refs)
        (self.game/"reference.txt").write_text("changed")
        with self.assertRaises(ValueError):
            archive.pack(self.game,self.key,include=["reference.txt"])
        jobs.review(self.game, self.key, "revise", "fixture", "alter")
        note = self.game/workspace.HOME/"Main/Reviews"/(self.key+".json")
        save(note,dict(read(note),rights="other"))
        with self.assertRaises(ValueError):
            archive.pack(self.game,self.key)

    def test_wrong_project_extra_file_tamper_and_link(self):
        result, folder = self.transfer()
        def reject():
            with self.assertRaises(ValueError):
                archive.restore(self.other,result["package"])
            self.assertFalse((self.other/"Saved").exists())
        cfg = self.other/workspace.HOME/"project.json"
        original = read(cfg)
        save(cfg,dict(original,project_id="Other"))
        reject()
        save(cfg,original)
        extra = folder/"unexpected"
        extra.write_text("not listed")
        reject()
        extra.unlink()
        artifact = jobs.job_path(folder,self.key)/"inputs/sample.txt"
        initial = artifact.read_bytes()
        artifact.write_text("tamper")
        reject()
        artifact.unlink()
        reject()
        duplicate = self.other/"link-target.txt"
        duplicate.write_bytes(initial)
        artifact.hardlink_to(duplicate)
        reject()
        with self.assertRaises(ValueError):
            archive.restore(self.other,"../game/"+result["package"])
