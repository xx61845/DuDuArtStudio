"""Exercise Studio's HTTP boundary against disposable workspaces."""
from io import BytesIO
import json
from pathlib import Path
import re
from unittest.mock import patch
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
from starlette.testclient import TestClient

from artstudio import __version__, jobs, workspace
from artstudio.studio import create_app


class StudioWebTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict("os.environ",DUDU_FEEDBACK=str(self.root/"web.sqlite3"),DUDU_ORIGIN="synthetic"))
        p=workspace.template("Main")
        p.update(draft=False, direction="Travel", rights="test", must=["clear"], reject=["noise"],
                 radio=dict(form="field", body="#122334", accent="#3D934A", knobs=2))
        workspace.initialize(self.root,"Sample","Main",data=p)
        origin = "http://127.0.0.1:8756"
        self.client = self.enterContext(TestClient(
            create_app(self.root, origin), base_url=origin, client=("127.0.0.1", 50000)))
        page = self.client.get("/")
        page.raise_for_status()
        self.assertIn(f"v{__version__}</span>", page.text)
        token = re.search(r'<meta name="studio-token" content="([^"]+)"', page.text)
        self.assertIsNotNone(token)
        self.client.headers.update({"Origin": origin, "X-Studio-Token": token[1]})
        self.order = dict(module="Main", kind="ui", asset="장비 아이콘", scene="default",
                          request="작은 화면에서 검토", knobs=None)

    def rejected(self, response):
        self.assertTrue(400 <= response.status_code < 500, response.status_code)
        self.assertIsInstance(response.json(), dict)

    def preview(self):
        response = self.client.post("/api/brief", json=self.order)
        response.raise_for_status()
        return response.json()

    def test_request_boundary_and_stale_settings(self):
        self.order.update(module="Main", kind="radio", asset="radio", knobs=1)
        preview = self.preview()
        self.assertEqual(preview["brief"]["radio"]["knobs"], 1)
        data = dict(self.order, digest=preview["digest"])
        for name, value in (("Origin", "https://example.com"), ("Host", "example.com"),
                            ("X-Studio-Token", "invalid"), ("Content-Type", "text/plain")):
            with self.subTest(header=name):
                self.rejected(self.client.post("/api/plan", headers={name: value}, json=data))
        self.rejected(self.client.post("/api/plan", json=dict(data, knobs=3)))
        self.assertEqual(self.client.get("/api/jobs").json(), [])

    def test_research_editor_matches_structured_api_and_rejects_duplicate_fields(self):
        study = dict(target="night", selection="shader", fit="compatible", cost="one pass", gap="glare",
                     apply="less gloss", comparison={"unavailable":"no reference"},
                     sources=[dict(type="internal", url="https://example.org/ref", use="lighting", rights="view")])
        self.order.update(requirements=dict(research=study, checks=["lighting"]))
        expected = self.preview()
        text = json.dumps(study)
        for bad in (text[:-1], text.replace('"type":', '"type":"official","type":')):
            self.order["requirements"]["research"] = bad
            self.rejected(self.client.post("/api/brief", json=self.order))
        self.order["requirements"]["research"] = text
        self.assertEqual(self.preview(), expected)
        data = self.client.post("/api/plan", json=dict(self.order, digest=expected["digest"])).json()
        self.assertEqual(jobs.load_order(jobs.job_path(self.root, data["id"])), expected["brief"])

    def test_submission_review_and_download_integrity(self):
        data = dict(self.order, digest=self.preview()["digest"])
        plan = self.client.post("/api/plan", json=data)
        plan.raise_for_status()
        key = plan.json()["id"]
        self.assertEqual(jobs.inspect(self.root, key)["status"], "planned")
        png = BytesIO()
        Image.new("RGB", (8, 8), "blue").save(png, "PNG")
        source = b"<svg/>"
        produce = f"/api/produce/{key}"
        fields = dict(mode="submit", maker="fixture", rights="local test")
        files = {"source": ("icon.svg", source), "evidence": ("proof.png", png.getvalue())}
        duplicate = dict(files, evidence=files["source"])
        self.rejected(self.client.post(produce, data=fields, files=duplicate))
        self.assertEqual(jobs.inspect(self.root, key)["status"], "planned")
        self.assertEqual(self.client.post(produce, data=fields, files=files).status_code, 202)
        state = self.client.get(f"/api/job/{key}").json()
        self.assertEqual(state["status"], "candidate", state)
        self.assertEqual(state["brief"]["request"], self.order["request"])
        self.assertEqual(state["checks"]["scope"], "file integrity only")
        self.assertIn("inputs/icon.svg", state["files"])
        url = f"/file/{key}/inputs/icon.svg"
        download = self.client.get(url)
        self.assertEqual(download.content, source)
        self.assertIn("attachment", download.headers["content-disposition"])
        self.assertEqual(self.client.get(f"/file/{key}/inputs/proof.png").content, png.getvalue())
        self.rejected(self.client.get(f"/file/{key}/started.txt"))

        review = f"/api/review/{key}"
        decision = dict(decision="revise", reviewer="fixture", note="색상 수정")
        self.rejected(self.client.post(review, json=dict(decision, confirm="wrong")))
        decision["confirm"] = key
        self.client.post(review, json=decision).raise_for_status()
        self.rejected(self.client.post(review, json=dict(decision, note="overwrite")))
        state = jobs.inspect(self.root, key)
        self.assertEqual(state["review"]["note"], "색상 수정")
        self.assertFalse(state["engine_approved"])
        from artstudio import feedback
        from contextlib import closing
        with closing(feedback.connect()) as db:
            logged={r[0] for r in db.execute("SELECT operation FROM events WHERE surface='web' AND outcome='success'")}
            self.assertTrue({"plan","queue","produce","review"}<=logged)

        (jobs.job_path(self.root, key) / "inputs/icon.svg").write_bytes(b"changed")
        self.rejected(self.client.get(url))
        self.assertEqual(self.client.get("/api/jobs").json()[0]["status"], "invalid")

    def test_web_to_cli_to_web_revision(self):
        from artstudio import dudu
        from artstudio.project import read,save
        p=self.root/workspace.HOME/"Main/profile.json"
        profile=read(p)
        profile["scenes"]["default"]["views"]={"front":"앞","back":"뒤"}
        save(p,profile)
        self.order.update(kind="radio",knobs=1,view="front")
        def issue():
            result=self.client.post("/api/plan",json=dict(self.order,digest=self.preview()["digest"]))
            result.raise_for_status()
            return result.json()["id"]
        def cli(*args):
            return dudu.execute(dudu.parser().parse_args(["--workspace",str(self.root),*args]))
        first=issue()
        opts=[self.order["asset"],"--parent",first,"--view","back","--request","changed"]
        stamp=cli("brief",*opts)["brief_sha256"]
        second=cli("plan",*opts,"--expect",stamp)["id"]
        self.order=dict(asset=self.order["asset"],parent=second)
        inherited=self.preview()["brief"]
        self.assertEqual((inherited["view"],inherited["request"],inherited["radio"]["knobs"]),("back","changed",1))
        self.order.update(view="",request="",knobs=None)
        third=issue()
        resolved=jobs.load_order(jobs.job_path(self.root,third))
        self.assertEqual((resolved["view"],resolved["request"],resolved["radio"]["knobs"]),(None,"",2))
        self.assertEqual(resolved["parent"],second)
        self.rejected(self.client.post("/api/brief",content='{"asset":"x","view":"front","view":"back"}',
                                      headers={"content-type":"application/json"}))

    def test_failed_job_keeps_diagnostic_and_accepts_child(self):
        from artstudio.project import save
        data = dict(self.order, digest=self.preview()["digest"])
        key = self.client.post("/api/plan", json=data).json()["id"]
        path = jobs.job_path(self.root, key)
        (path/"started.txt").write_text(jobs.now())
        (path/"host.log").write_text("ValueError: No renderable static mesh faces")
        save(path/"failure.json", dict(reason="Host failed", time=jobs.now()))
        state = self.client.get("/api/job/"+key).json()
        self.assertIn("정적 메시", state["failure"]["tip"])
        self.assertFalse(state["running"])
        self.order["parent"] = key
        self.rejected(self.client.post("/api/plan", json=dict(data, parent=key)))
        child = self.client.post("/api/plan", json=dict(self.order, digest=self.preview()["digest"]))
        self.assertEqual(jobs.inspect(self.root, child.json()["id"])["parent"], key)
