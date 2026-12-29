from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from artstudio import evidence
from artstudio.project import save, sha


def label(view="front", **options):
    return dict(role="frame", view=view, environment="night", state="idle", **options)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.x, self.y = root/"first", root/"second"
        for folder in self.x, self.y:
            (folder/"inputs").mkdir(parents=True)
            (folder/"inputs/source.svg").write_text("test")

    def receipt(self, folder, frames, **options):
        source = "inputs/source.svg"
        files = [source]
        for name, kind in frames.items():
            path = folder/"inputs"/name
            if isinstance(kind, bytes):
                path.write_bytes(kind)
            else:
                mode = "RGBA" if kind in ("alpha","opaque") else "RGB"
                image = Image.new(mode,(100, 99 if kind=="short" else 100),"black")
                if kind in ("alpha","bright","low"):
                    fill = (0,0,0,0) if kind=="alpha" else (255 if kind=="bright" else 1,)*3
                    image.paste(fill,(20,30,30,40))
                if kind=="motion":
                    image.save(path,save_all=True,append_images=[Image.new(mode,image.size,"red")])
                else:
                    image.save(path)
            files.append("inputs/"+name)
        checks = evidence.register(folder,files,source,**options)
        return dict(checks=checks,source=source,files={n:sha(folder/n) for n in files})

    def compare(self, a, b, pair=None):
        result = evidence.compare(self.x,self.y,a,b,pair=pair)
        for side, receipt in (("left",a),("right",b)):
            self.assertCountEqual([row[side] for row in result["pairs"] if row[side]],receipt["files"])
        self.assertTrue(all(bool(p["metrics"]) != bool(p["reason"]) for p in result["pairs"]))
        return result

    def test_reordered_renamed_and_alpha(self):
        labels = {k+".png":label(k) for k in ("a","b","c","d")}
        a = self.receipt(self.x,{"a.png":"black","b.png":"opaque","c.png":"black","d.png":"black"},labels=labels)
        labels["new.png"] = labels.pop("d.png")
        b = self.receipt(self.y,{"new.png":"bright","b.png":"alpha","c.png":"low","a.png":"black"},
                         labels=labels,preview="a.png")
        self.assertEqual(a["checks"]["preview"],"inputs/a.png")
        result = self.compare(a,b)
        self.assertEqual(result["compared"],4)
        self.assertEqual(result["image_difference"],dict(rgb_mad=0,change_pct=0))
        metrics = [p["metrics"] for p in result["pairs"] if p["metrics"]]
        self.assertEqual([m["rgb_mad"] for m in metrics],[0,0,.01,2.55])
        self.assertEqual([m["alpha_mad"] for m in metrics],[None,2.55,None,None])
        self.assertEqual([m["changed_pct"] for m in metrics],[0,1,1,1])
        self.assertEqual([m["change_pct"] for m in metrics],[0,0,0,1])
        self.assertEqual({f["change"] for f in result["files"]},{"same","modified","removed","added"})

    def test_legacy_manual_and_ambiguous(self):
        a = self.receipt(self.x,{"1.png":"black","manual.txt":b"text"})
        a["checks"].pop("labels")
        b = self.receipt(self.y,{"1.png":"bright","2.png":"black"},labels={"1.png":label(),"2.png":label()})
        pair = ("inputs/1.png", "inputs/1.png")
        self.assertNotIn("image_difference",self.compare(a,b))
        self.assertEqual(self.compare(a,b,pair)["pairs"][0]["metrics"]["rgb_mad"],2.55)
        a["checks"]["labels"] = {pair[0]:label()}
        self.assertEqual(self.compare(a,b)["compared"],0)
        for invalid in ("../1.png","inputs/source.svg","inputs/ghost.png"):
            with self.assertRaises(ValueError):
                self.compare(a,b,(invalid,pair[1]))

    def test_mismatch_and_unsupported(self):
        a = self.receipt(self.x,{"1.png":"black"},labels={"1.png":label()})
        for kind, right in (("opaque",label()),("short",label()),("motion",label()),("black",label("back")),
                            ("black",label(camera="35mm"))):
            with self.subTest(kind=kind,right=right):
                b = self.receipt(self.y,{"1.png":kind},labels={"1.png":right})
                for pair in (None,("inputs/1.png",)*2):
                    result = self.compare(a,b,pair)
                    self.assertEqual(result["compared"],0)
                    self.assertNotIn("image_difference",result)

    def test_reject_bad_secondary_and_metadata(self):
        with self.assertRaisesRegex(ValueError, "2.PNG"):
            self.receipt(self.x,{"1.png":"black","2.PNG":b"bad"})
        for invalid in (dict(preview="source.svg"), dict(labels={"wrong":label()}),
                        dict(labels={"1.png":label("")}),dict(labels={"1.png":label(unknown="value")})):
            with self.assertRaises(ValueError):
                self.receipt(self.x,{"1.png":"black"},**invalid)

    def test_controlled_lighting_is_not_a_revision_pair(self):
        def baked(folder, power):
            names = ["asset/A.png","asset/B.png","design/preview.png","asset/report.json","inputs/source.svg"]
            (folder/"asset").mkdir()
            (folder/"design").mkdir()
            for name in names[:3]:
                Image.new("RGB",(20,20),"red").save(folder/name)
            save(folder/names[3],dict(key_energy_B_w=power))
            return dict(checks=dict(triangles=2),source=names[-1],design=dict(form="home"),
                        files={n:sha(folder/n) for n in names})
        a,b = baked(self.x,1),baked(self.y,2)
        result = self.compare(a,b)
        self.assertEqual(result["compared"],2)
        self.assertTrue(all(p["left"]==p["right"] for p in result["pairs"] if p["metrics"]))
        self.assertEqual(self.compare(a,b,("asset/A.png","asset/B.png"))["compared"],0)
