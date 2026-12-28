import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from artstudio import jobs, orders, profile_report
from artstudio.project import read, save
from artstudio.workspace import HOME, initialize


def snapshot(page):
    source = page.read_text(encoding="utf8")
    return json.loads(source.split('<script type="application/json" id="data">')[1].split("</script>")[0])


class ReportTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = initialize(self.root, "Sample", "Main")

    def test_kind_specific_criteria_are_not_inherited_by_ui(self):
        data=read(self.path)
        data.update(draft=False,direction="Game",rights="local",must=["clear"],reject=["noise"],
                    criteria={"prop":{"must":["knob"],"reject":["wrong pivot"]},
                              "ui":{"must":["north"],"reject":["unreadable"]}})
        save(self.path,data)
        scene=snapshot(profile_report.publish(self.root))["profiles"][0]["scenes"][0]
        for choice in scene["choices"]:
            b=orders.brief(self.root,"test",kind=choice["kind"])
            for k in ("must","reject"):
                self.assertEqual(scene[k]+choice["criteria"][k],b[k])
            self.assertEqual("knob" in b["must"],choice["kind"]=="prop")
            self.assertEqual("unreadable" in b["reject"],choice["kind"]=="ui")

    def test_explanation_tracks_brief_and_keeps_invalid_scene_visible(self):
        draft = profile_report.publish(self.root)
        self.assertTrue(snapshot(draft)["profiles"][0]["draft"])
        profile = read(self.path)
        profile.update(draft=False, direction='</script><img src="file:///missing.jpg">', rights="시험",
                       must=["확대"], reject=["축소"])
        profile["scenes"]["Bad"] = dict(profile["scenes"]["default"], ref="missing.png")
        save(self.path, profile)
        (self.root/HOME/"Broken").mkdir()
        cfg = (self.root/HOME/"project.json").read_bytes()
        order = orders.brief(self.root, "상자")
        first = jobs.plan(self.root, order)
        page = profile_report.publish(self.root)
        self.assertNotIn(profile["direction"], page.read_text(encoding="utf8"))
        data = snapshot(page)
        self.assertEqual(len(data["errors"]), 2)
        self.assertEqual(len(data["profiles"]), 1)
        item = data["profiles"][0]
        self.assertEqual(item["direction"], order["direction"])
        scene, = item["scenes"]
        self.assertEqual(scene["must"], order["must"])
        prop = next(c for c in scene["choices"] if c["kind"] == "prop")
        self.assertEqual(prop["rules"], order["rules"])
        self.assertEqual(prop["departments"], list(order["departments"]))
        self.assertEqual(prop["latest"]["id"], first["id"])
        self.assertEqual(prop["latest"]["profile"], order["profile_sha256"])
        self.assertEqual(prop["latest"]["must"], order["must"])
        stamp = page.stat().st_mtime_ns
        self.assertEqual(profile_report.publish(self.root).stat().st_mtime_ns, stamp)
        self.assertEqual(cfg, (self.root/HOME/"project.json").read_bytes())

    def test_prior_job_keeps_original_rules_and_failure_state(self):
        data = read(self.path)
        data.update(draft=False, direction="풍경", rights="시험", must=["배경 그늘"], reject=["왜곡"])
        save(self.path, data)
        job = jobs.plan(self.root, orders.brief(self.root, "상자"))
        folder = jobs.job_path(self.root, job["id"])
        (folder/"started.txt").touch()
        save(folder/"failure.json", {"time": jobs.now(), "reason": "테스트용 중단"})
        save(self.path, dict(data, must=["일출 조명"]))
        scene = snapshot(profile_report.publish(self.root))["profiles"][0]["scenes"][0]
        latest = scene["choices"][0]["latest"]
        self.assertEqual(latest["status"], "failed")
        self.assertEqual((scene["must"][0], latest["must"][0]), ("일출 조명", "배경 그늘"))

    def test_never_overwrite_user_index(self):
        page = self.root/HOME/"index.html"
        page.write_text("handmade", encoding="utf8")
        with self.assertRaises(ValueError):
            profile_report.publish(self.root)
        self.assertEqual(page.read_text(encoding="utf8"), "handmade")
