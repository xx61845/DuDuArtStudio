import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from artstudio import jobs, orders, profile_report
from artstudio.project import read, save, sha
from artstudio.workspace import HOME, initialize


class PreviewTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = initialize(self.root, "Sample", "Main")
        self.p = read(self.path)
        self.default = self.p["scenes"]["default"]

    def report(self):
        result = profile_report.generate(self.root)
        html = Path(result["report"]).read_text(encoding="utf8")
        page = json.loads(html.split('<script type="application/json" id="data">')[1].split("</script>")[0])
        self.assertEqual(result["errors"],page["errors"])
        return page

    def test_draft_preview_cannot_issue_a_job_and_keeps_conflict_sources(self):
        self.p["must"] = ["실루엣"]
        self.p["criteria"]["material"] = dict(must=["면 확인"],reject=["실루엣"])
        self.default["views"] = {"front":"정면"}
        save(self.path,self.p)
        before = {p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        b = orders.brief(self.root,"상자",kind="material",view="front",preview=True)
        self.assertTrue(b["preview"] and b["draft"] and not b["allow_import"])
        self.assertEqual(b["pending"],["draft","direction","rights","reject"])
        self.assertEqual(b["setup"],self.default["setup"]+" · 정면")
        self.assertEqual(list(b["departments"]),["material","lighting","technical"])
        self.assertEqual(b["must"],["실루엣"]+self.default["must"]+["면 확인"])
        self.assertTrue({"brief_sha256","profile_sha256","pipeline_sha256","schema"}.isdisjoint(b))
        conflict, = b["errors"]
        self.assertEqual(conflict["must"],["profile.must"])
        self.assertEqual(conflict["reject"],["criteria.material.reject"])
        with self.assertRaises(ValueError):
            jobs.plan(self.root,b)
        with self.assertRaisesRegex(ValueError,"초안"):
            orders.brief(self.root,"상자")
        self.assertFalse((self.root/"Saved").exists())
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.assertEqual(self.report()["errors"],b["errors"])
        self.p.update(draft=False,direction="실내",rights="로컬",reject=["손상"])
        save(self.path,self.p)
        with self.assertRaisesRegex(ValueError,"같은 문장"):
            orders.brief(self.root,"상자",kind="material")
        self.assertIn("pipeline_sha256",orders.brief(self.root,"상자"))

    def test_shared_views_assets_and_reference_scope(self):
        self.p["bindings"] = {}
        for n in range(77):
            path = self.root/f"c{n}.json"
            save(path,dict(fov=60))
            self.p["bindings"][f"cam{n}"] = dict(ref=path.name,sha256=sha(path))
        asset = self.root/"box.obj"
        asset.write_text("asset")
        self.p["bindings"]["box"] = dict(ref=asset.name,sha256=sha(asset))
        for n in range(112):
            key = str(n%20)
            scene = self.p["scenes"].setdefault(key,dict(self.default,views={}))
            scene["views"][f"v{n%77}"] = dict(camera=f"cam{n%77}",description=f"구도 {n%77}")
        self.p["scenes"]["0"]["assets"] = ["box"]
        self.p["references"] = [dict(title=f"자료 {i}",url="https://example.org/",lesson="근거",
                                    kinds=["material" if i<4 else "animation"],scenes=["0"])
                                for i in range(190)]
        save(self.path,self.p)
        page = self.report()
        self.assertEqual(page["errors"],[])
        scenes = page["profiles"][0]["scenes"]
        self.assertEqual(len(scenes),21)
        self.assertEqual(sum(len(s["views"]) for s in scenes),112)
        self.assertEqual(len(set().union(*(s["views"] for s in scenes))),77)
        b = orders.brief(self.root,"상자",scene="0",view="v0",kind="material",preview=True)
        self.assertEqual(b["references"],self.p["references"][:4])
        self.assertFalse(orders.brief(self.root,"상자",scene="1",kind="material",preview=True)["references"])
        self.assertEqual(set(b["inputs"]),{"box.obj","c0.json"})
        save(self.root/"c0.json",dict(fov=70))
        asset.unlink()
        errors = self.report()["errors"]
        self.assertCountEqual([(e["code"],e["scene"]) for e in errors],
                              [("reference_unavailable","0"),("binding_changed","0"),("binding_changed","17")])
        self.assertFalse(orders.brief(self.root,"상자",scene="17",view="v17",preview=True)["errors"])
        self.p.update(draft=False,direction="실내",rights="로컬",must=["확인"],reject=["손상"])
        save(self.path,self.p)
        with self.assertRaisesRegex(ValueError,"재검토"):
            orders.brief(self.root,"상자",scene="17",view="v0")

    def test_report_errors_recover_and_ignore_duplicate_diagnoses(self):
        self.default["ref"] = "sample.txt"
        save(self.path,self.p)
        initialize(self.root,None,"Other")
        config = self.root/HOME/"project.json"
        save(config,dict(read(config),default_profile=None))
        (self.root/HOME/"Missing").mkdir()
        self.assertCountEqual([e["code"] for e in self.report()["errors"]],
                              ["profile_selection","invalid_profile","reference_unavailable"])
        (self.root/"sample.txt").write_text("valid")
        (self.root/HOME/"Missing").rmdir()
        save(config,dict(read(config),default_profile="Main"))
        self.assertEqual(self.report()["errors"],[])
        self.default["views"] = {"front":{"description":"미등록","camera":"unknown"}}
        save(self.path,self.p)
        error, = self.report()["errors"]
        self.assertEqual(error["code"],"invalid_profile")
        self.assertFalse((self.root/"Saved").exists())

    def test_rebuilds_tampered_timestamp(self):
        page = profile_report.publish(self.root)
        page.write_text(page.read_text(encoding="utf8").replace("<time>","<time><script>bad()</script>"),encoding="utf8")
        self.assertNotIn("bad()",profile_report.publish(self.root).read_text(encoding="utf8"))
