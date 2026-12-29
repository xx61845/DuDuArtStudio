"""Keep real revision boundaries and evidence gaps visible across entry points."""
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import redirect_stderr
from io import StringIO
import unittest

from PIL import Image

from artstudio import dudu, jobs, orders, workspace
from artstudio.project import read, save, sha


class Renewal(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        p = workspace.template("Main")
        p.update(draft=False, direction="Foundry", rights="test", must=["clear"], reject=["noise"],
                 bindings={}, radio=dict(form="home", body="#112233", accent="#ABCDEF", knobs=2))
        p["scenes"]["bay"] = dict(p["scenes"]["default"], ref="shared", views={})
        (self.root/"shared").write_text("day")
        for view in ("front", "back"):
            (self.root/view).write_text(view)
            p["bindings"][view] = dict(ref=view, sha256=sha(self.root/view))
            p["scenes"]["bay"]["views"][view] = dict(description=view, camera=view)
        self.path = workspace.initialize(self.root, "Forge", "Main", data=p)

    def cli(self, *args):
        return dudu.execute(dudu.parser().parse_args(["--workspace", str(self.root), *args]))

    def test_parent_seal_inheritance_and_reset(self):
        from artstudio.studio import new_brief
        def original():
            return self.cli("plan", "Dial", "--kind", "radio", "--scene", "bay", "--view", "front",
                            "--request", "first", "--knobs", "1")["id"]
        a,b = original(),original()
        args = ["Dial", "--parent", a]
        old = jobs.load_order(jobs.job_path(self.root,a))
        cfg = self.root/workspace.HOME/"project.json"
        save(cfg,dict(read(cfg),default_profile="Other"))
        web, seal = new_brief(self.root, dict(asset="Dial", parent=a))
        self.assertEqual(self.cli("brief", *args)["brief_sha256"], seal)
        for key in ("module","kind","scene","inputs","view","radio","request"):
            self.assertEqual(old[key], web[key])
        for opts in ([],["--expect",orders.digest(old)],["--expect",self.cli("brief","Dial","--parent",b)["brief_sha256"]]):
            with self.assertRaises(ValueError):
                self.cli("plan",*args,*opts)
        with self.assertRaises(ValueError):
            new_brief(self.root,dict(asset="Other",parent=a))
        (self.root/"front").write_text("changed")
        with self.assertRaises(ValueError):
            self.cli("plan",*args,"--expect",seal)
        self.assertEqual(len(list(jobs.inventory(self.root))),2)
        change = [*args,"--view","back","--request","next"]
        updated = self.cli("brief",*change)
        self.assertEqual(updated["changes"]["removed"], ["front"])
        child = self.cli("plan",*change,"--expect",updated["brief_sha256"])["id"]
        reset = ["Dial","--parent",child,"--clear-view","--clear-request","--reset-knobs"]
        clean,seal = new_brief(self.root,dict(asset="Dial",parent=child,view="",request="",knobs=None))
        self.assertEqual([clean["view"],clean["request"],clean["radio"]["knobs"],list(clean["inputs"])],
                         [None,"",2,["shared"]])
        self.assertEqual(self.cli("brief",*reset)["brief_sha256"],seal)
        (self.root/"shared").write_text("night")
        with self.assertRaises(ValueError):
            self.cli("plan",*reset,"--expect",seal)
        save(self.path,dict(read(self.path),direction="New"))
        with self.assertRaises(ValueError):
            self.cli("brief",*reset)
        fresh = self.cli("brief","Dial","--based-on",child)
        self.assertNotIn("parent",fresh)
        self.assertEqual(fresh["based_on"],child)
        self.assertEqual(old,jobs.load_order(jobs.job_path(self.root,a)))

    def test_ambiguous_options_rejected(self):
        for args in (["--view","front","--view","back"],["--view","front","--clear-view"],
                     ["--request","x","--clear-request"],["--reset-knobs","--knobs","2"]):
            with redirect_stderr(StringIO()),self.assertRaises(SystemExit):
                self.cli("plan","Dial","--scene","bay",*args)
        self.assertFalse((self.root/"Saved").exists())

    def test_captures_and_preservation(self):
        labels = {v+".png":dict(role="frame",view=v,environment="night",state="still") for v in ("front","back")}
        req = dict(captures=list(labels.values()),preserve=["pivot"],checks=["read at 5 m"])
        save(self.root/"contract.json",req)
        args = ["Dial","--scene","bay","--requirements","contract.json"]
        b = self.cli("brief",*args)
        self.assertEqual(set(b["inputs"]),{"front","back","shared"})
        key = self.cli("plan",*args,"--expect",b["brief_sha256"])["id"]
        (self.root/"dial.obj").write_text("fixture")
        src = ["--source","dial.obj","--maker","test","--rights","local"]
        with self.assertRaisesRegex(ValueError,"submit"):
            self.cli("build",key,*src)
        self.assertEqual(jobs.inspect(self.root,key)["status"],"planned")
        Image.new("RGB",(10,10),"red").save(self.root/"front.png")
        save(self.root/"labels.json",{"front.png":labels["front.png"]})
        result = self.cli("submit",key,*src,"--evidence","front.png","--labels","labels.json")
        checks = result["verification"]["items"]
        self.assertTrue(any(i["status"]=="unmet" and "back" in i["name"] for i in checks))
        self.assertTrue(any(i["status"]=="unverified" and "5 m" in i["name"] for i in checks))
        self.assertFalse(result["engine_approved"])
        child = self.cli("brief","Dial","--parent",key)
        self.cli("review",key,"revise","--reviewer","fixture","--note","missing")
        with self.assertRaises(ValueError):
            self.cli("plan","Dial","--parent",key,"--expect",child["brief_sha256"])
        path = jobs.job_path(self.root,key)
        sealed = {p:p.read_bytes() for p in path.rglob("*") if p.is_file()}
        Image.new("RGB",(10,10),"blue").save(self.root/"back.png")
        save(self.root/"extra.json",{"back.png":labels["back.png"]})
        args = ["capture",key,"--evidence","back.png","--labels","extra.json",*src[2:],"--source-sha256"]
        with self.assertRaises(ValueError):
            self.cli(*args,"0"*64)
        after = self.cli(*args,result["source_sha256"])
        self.assertEqual(after["status"],"revise")
        self.assertFalse(any(i["status"]=="unmet" for i in after["verification"]["items"]))
        self.assertEqual(sealed,{p:p.read_bytes() for p in sealed})
        page = Path(self.cli("gallery")["gallery"]).read_text(encoding="utf8")
        self.assertIn("inputs/front.png",page)
        self.assertIn(next(iter(after["captures"][0]["files"])),page)
        self.assertIn("미검증 · read at 5 m",page)
        self.assertEqual(len(self.cli("jobs","--asset","Dial")),1)
        self.assertEqual(self.cli("jobs","--asset","Other"),[])
        self.assertEqual(self.cli("compare",key,key)["coverage"],dict(required=2,compared=2,missing=[]))
        package = self.cli("pack",key,"--include","front")
        restored = self.cli("restore",package["package"])
        self.assertTrue(restored["review_verified"])
        self.assertFalse(restored["complete"])
        self.assertEqual(len(self.cli("jobs")),1)
        (path/next(iter(after["captures"][0]["files"]))).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.cli("inspect",key)
