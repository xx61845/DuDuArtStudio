from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import shutil

from artstudio import dudu, jobs, orders, workspace
from artstudio.project import read, save


class WorkspaceTests(TestCase):
    def setUp(self):
        self.base=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.game=self.base/"첫 프로젝트"
        self.game.mkdir()
        (self.game/".git").mkdir()
        self.home=self.game/workspace.HOME
        self.config=self.home/"project.json"

    def cli(self,*args):
        return dudu.execute(dudu.parser().parse_args(["--workspace",str(self.game),*args]))

    def create(self,game=None,name="Main",pid="Ocean"):
        root=game or self.game
        data=workspace.template(name)
        data.update(draft=False,direction=(pid or "variant")+name,rights="test only",
                    must=["inspect"],reject=["no proof"])
        return workspace.initialize(root,pid,name,data=data)

    def test_discovery_concurrent_init_and_wrong_name(self):
        with self.assertRaises(ValueError):
            self.cli("doctor")
        self.assertFalse(self.home.exists())
        def create(_):
            try:
                self.create()
                return 1
            except (OSError,ValueError):
                return 0
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(create,range(2))),1)
        child=self.game/"Content"
        child.mkdir()
        self.assertEqual(workspace.discover(child),self.game)
        with self.assertRaises(ValueError):
            workspace.initialize(child,"Other","Main")
        (child/".git").mkdir()
        with self.assertRaises(ValueError):
            workspace.discover(child)
        with self.assertRaises(ValueError):
            self.cli("plan","Chair","--profile","ghost")
        self.assertFalse((self.game/"Saved").exists())
        (self.game/"Wrong.uproject").touch()
        with self.assertRaises(ValueError):
            self.cli("plan","Chair")
        (self.game/"Ocean.uproject").touch()
        with self.assertRaises(ValueError):
            self.cli("doctor")

    def test_two_sessions_same_name_and_foreign_job(self):
        self.create()
        self.create(name="Close",pid=None)
        extra=self.base/"Second"
        extra.mkdir()
        self.create(extra,pid="Ridge")
        self.assertNotEqual(orders.brief(extra,"Beacon")["direction"], orders.brief(self.game,"Beacon")["direction"])
        def plan(name):
            return jobs.plan(self.game, orders.brief(self.game,"Beacon",module=name))["id"]
        with ThreadPoolExecutor(2) as pool:
            main,close=pool.map(plan,["Main","Close"])
        self.cli("use","Close")
        self.assertEqual(jobs.inspect(self.game,main)["module"],"Main")
        with self.assertRaises(ValueError):
            self.cli("plan","Beacon","--parent",main)
        shutil.copytree(jobs.job_path(self.game,main),jobs.job_path(extra,main))
        with self.assertRaises(ValueError):
            jobs.inspect(extra,main)
        save(self.config,dict(read(self.config),default_profile=None))
        with self.assertRaises(ValueError):
            self.cli("plan","Beacon")
        self.assertEqual(jobs.inspect(self.game,close)["module"],"Close")

    def test_reject_draft_and_mismatched_versions(self):
        self.cli("init","Ocean")
        with self.assertRaises(ValueError):
            self.cli("plan","Asset")
        self.assertEqual(read(self.config)["schema"],1)
        self.assertEqual(read(self.home/"Main/profile.json")["schema"],1)
        save(self.config,dict(read(self.config),studio_version="1.9.9"))
        self.assertEqual(self.cli("modules")["studio_version"],"1.9.9")
        with self.assertRaises(ValueError):
            self.cli("report")

    def test_stale_preview_unavailable_evidence_and_missing_host(self):
        p=self.create()
        with mock.patch.object(dudu.hosts,"blender",side_effect=ValueError("missing")):
            self.assertIsNone(self.cli("doctor")["blender"])
        before=self.cli("brief","Lantern")
        scene=read(p)
        scene["scenes"]["default"].update(ref="example.txt",views={"front":"Head-on"})
        save(p,scene)
        ref=self.game/"example.txt"
        ref.write_text("version https://git-lfs.github.com/spec/v1")
        with self.assertRaises(ValueError):
            self.cli("brief","Lantern")
        ref.write_text("real reference")
        with self.assertRaises(ValueError):
            self.cli("plan","Lantern","--expect",before["brief_sha256"])
        job=self.cli("plan","Lantern","--view","front")
        ref.write_text("changed")
        with self.assertRaisesRegex(ValueError,"참조"):
            self.cli("build",job["id"])
        self.assertEqual(self.cli("inspect",job["id"])["status"],"planned")

    def test_durable_decisions_without_local_artifacts(self):
        self.create()
        for n in ("source.svg","evidence.txt"):
            (self.game/n).write_text("fixture")
        def submit(name):
            key=self.cli("plan","Icon","--kind","ui","--profile",name)["id"]
            self.cli("submit",key,"--source","source.svg","--evidence","evidence.txt",
                     "--rights","fixture","--maker","test")
            return key
        first=submit("Main")
        self.create(name="Alt",pid=None)
        second=submit("Alt")
        with self.assertRaises(ValueError):
            self.cli("compare",first,second)
        self.cli("review",first,"revise","--reviewer","fixture","--note","larger")
        self.assertTrue(self.cli("decisions")[0]["verified"])
        (self.game/"Saved").rename(self.game/"unavailable")
        self.assertFalse(self.cli("decisions")[0]["verified"])
        self.assertEqual(self.cli("library"),[])
