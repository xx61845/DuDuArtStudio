from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from PIL import Image

from artstudio import archive, jobs, orders, workspace
from artstudio.project import sha


class Research(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        profile = workspace.template("Main")
        profile.update(draft=False, direction="Night", rights="test", must=["clear"], reject=["noise"])
        workspace.initialize(self.root,"Sample","Main",data=profile)
        (self.root/"notes.txt").write_text("fixture")
        for name,color in (("ref.png","red"),("test.png","blue")):
            Image.new("RGB",(4,4),color).save(self.root/name)
        self.study = dict(target="Wet highlights",selection="shader",fit="PBR",cost="one mask",
                          gap="dull",apply="use clearcoat",sources=[
                              dict(type="official",url="https://example.org/ref",use="look",rights="view"),
                              dict(type="internal",file="notes.txt",use="method",rights="test")],
                          comparison=dict(reference="ref.png",candidate="test.png",conditions="50mm A"))

    def brief(self, **changes):
        return orders.brief(self.root,"Tile",kind="material",requirements={"research":dict(self.study,**changes)})

    def submit(self, key):
        return jobs.produce(self.root,key,source="notes.txt",evidence=["test.png"],
                            maker="test",rights="test",manual=True)

    def test_seal_revise_review_and_selective_archive(self):
        order = self.brief()
        self.assertEqual(order["inputs"],{p:sha(self.root/p) for p in ("notes.txt","ref.png","test.png")})
        key = jobs.plan(self.root,order)["id"]
        state = self.submit(key)
        checks = {i["name"]:i for i in state["verification"]["items"]}
        self.assertEqual(checks["자료 선택 · Wet highlights"]["status"],"unverified")
        self.assertEqual(checks["대표 화면 대조"]["evidence"],["ref.png","test.png"])
        self.assertEqual(checks["대표 화면 대조"]["status"],"unverified")
        child = orders.brief(self.root,"Tile",parent=key)
        self.assertEqual(child["requirements"],order["requirements"])
        self.assertEqual(child["inputs"],order["inputs"])
        clear = orders.brief(self.root,"Tile",parent=key,requirements={})
        self.assertFalse(clear["inputs"])
        self.assertEqual(archive.pack(self.root,key)["omitted_inputs"],order["inputs"])
        self.assertTrue(archive.pack(self.root,key,include=order["inputs"])["complete"])

    def test_changes_before_plan_and_production(self):
        order = self.brief()
        key = jobs.plan(self.root,order)["id"]
        Image.new("RGB",(4,4),"green").save(self.root/"test.png")
        with self.assertRaises(ValueError):
            jobs.plan(self.root,order)
        with self.assertRaises(ValueError):
            self.submit(key)
        self.assertEqual(jobs.inspect(self.root,key)["status"],"planned")
        self.assertEqual(orders.brief(self.root,"Tile",parent=key)["changes"]["changed"],["test.png"])

    def test_unavailable_distinct_from_invalid(self):
        order = self.brief(comparison={"unavailable":"lighting unknown"})
        self.assertIn("lighting unknown"," ".join(order["warnings"]))
        item = next(i for i in self.submit(jobs.plan(self.root,order)["id"])["verification"]["items"]
                    if i["name"]=="대표 화면 대조")
        self.assertEqual(item["status"],"unverified")
        self.assertIn("lighting unknown",item["reason"])
        source, local = self.study["sources"]
        pair = self.study["comparison"]
        for changes in ({"selection":"unknown"},{"cost":" "},{"sources":[]},
                        {"sources":[dict(source,type="unsure")]},{"sources":[dict(source,url="file:///file")]},
                        {"sources":[dict(local,file="../outside")]},{"comparison":{"unavailable":""}},
                        {"comparison":dict(pair,unavailable="also")},{"comparison":dict(pair,conditions="")},
                        {"comparison":dict(pair,candidate="notes.txt")}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.brief(**changes)
        candidate = self.root/"test.png"
        for payload in ((self.root/"ref.png").read_bytes(), b"not png"):
            candidate.write_bytes(payload)
            with self.assertRaises(ValueError):
                self.brief()
        candidate.unlink()
        preview = orders.brief(self.root,"Tile",preview=True,requirements={"research":self.study})
        self.assertEqual(preview["errors"][0]["code"],"research_unavailable")
        self.assertNotIn("profile_sha256",preview)
        with self.assertRaises(ValueError):
            self.brief()

    def test_source_cannot_probe_sibling_profiles_or_another_game(self):
        workspace.initialize(self.root,None,"Other")
        nested = self.root/"Nested"
        nested.mkdir()
        (nested/"project.godot").touch()
        (nested/"file").write_text("private")
        (self.root/"copy").hardlink_to(self.root/"notes.txt")
        for name in (workspace.HOME+"/Other/profile.json","Nested/file","copy"):
            with self.subTest(file=name), self.assertRaises(ValueError):
                self.brief(sources=[dict(self.study["sources"][1],file=name)])
