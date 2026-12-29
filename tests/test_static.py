"""A static bake can succeed while losing the source assembly's functionality."""
from unittest import TestCase

from artstudio.hosts import static_summary


class StaticTests(TestCase):
    def setUp(self):
        part = dict(pivot_m=[0,0,0], material_slots=["paint"], uv_layers=["Paint","Lightmap"],
                    orientation="positive_volume", boundary_edges=0)
        self.fbx = dict(part, material_slots=["StudioSlot"], uv_layers=["StudioUV"],
                        dimensions_cm=[30,10.000003,18], triangles=12)
        self.report = dict(source_objects=[part], fbx_objects=[self.fbx], non_static_data=False,
                           uv={"layer":"StudioUV"}, mesh=dict(components_input=1, triangles=12,
                           origin_shift_m=[0,0,0], dimensions_cm=[30,10,18]))

    def test_pivot_and_structure(self):
        self.assertEqual(set(static_summary(self.report)["warnings"]), {"uv_rebuilt","material_slots_replaced"})
        self.report["source_objects"].append(dict(self.report["source_objects"][0], pivot_m=[.2,0,.15]))
        self.report["mesh"]["components_input"]=2
        self.report["non_static_data"]=True
        self.fbx.update(orientation="multiple_shells", dimensions_cm=[30,12,18])
        result = static_summary(self.report)
        self.assertTrue({"meshes_merged","pivot_changed","non_static_data","orientation_unverified",
                         "dimensions_changed"}.issubset(result["warnings"]))
        self.assertEqual((result["source"]["uv_layers"],result["fbx"]["uv_layers"]),(4,1))

    def test_direction_and_uncertainty(self):
        for orientation, code in (("negative_volume","inverted_faces_suspected"),
                                  ("inconsistent","inconsistent_winding"),
                                  ("open","orientation_unverified"),("mirrored","orientation_unverified")):
            with self.subTest(orientation=orientation):
                self.report["source_objects"][0]["orientation"]=orientation
                warnings = static_summary(self.report)["warnings"]
                self.assertIn(code,warnings)
                self.assertEqual("inverted_faces_suspected" in warnings,orientation=="negative_volume")

    def test_invalid_reimport_is_not_verified(self):
        for changed in (dict(triangles=11),dict(uv_layers=[]),dict(material_slots=[])):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                static_summary(dict(self.report,fbx_objects=[dict(self.fbx,**changed)]))
        with self.assertRaises(ValueError):
            static_summary(dict(self.report,fbx_objects=[]))
