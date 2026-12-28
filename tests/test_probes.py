from unittest import TestCase, mock

from artstudio import dudu, feedback, orders, probes


class ProbeTests(TestCase):
    def test_neutral_actions_and_counterexamples(self):
        with mock.patch("subprocess.Popen",side_effect=AssertionError("unexpected process")), \
             mock.patch.object(feedback,"record",side_effect=AssertionError("unexpected telemetry")):
            for reason, action, wrong in (
                ("draft","preview","references"), ("scene","scenes","views"),
                ("view","views","scenes"), ("ambiguous_profile","profiles","scenes"),
                ("missing_reference","references","inspect"), ("missing_input","inspect","references"),
            ):
                with self.subTest(reason=reason):
                    self.assertEqual(probes.verify(reason,action),"verified")
                    self.assertEqual(probes.verify(reason,wrong),"wrong_action")
            self.assertEqual(probes.verify("unknown","preview"),"unreproduced")
            self.assertEqual(probes.verify("draft","run --anything"),"wrong_action")

    def test_requires_real_evidence_in_both_fixtures(self):
        original = dudu.catalog
        def incomplete(root):
            data = original(root)
            for module in data["modules"]:
                if module["id"]=="Variant":
                    module["views"] = {}
            return data
        with mock.patch.object(dudu,"catalog",incomplete):
            self.assertEqual(probes.verify("view","views"),"wrong_action")
        with mock.patch.object(feedback,"classify",return_value=("denied","unknown")):
            self.assertEqual(probes.verify("draft","preview"),"unreproduced")

    def test_detects_evidence_and_rule_changes(self):
        original = dudu.catalog
        def tamper(root):
            (root/"unwanted.txt").touch()
            return original(root)
        with mock.patch.object(dudu,"catalog",tamper):
            self.assertEqual(probes.verify("scene","scenes"),"contaminated")
        def drift(root):
            orders.ROUTES["prop"] = "concept"
            return original(root)
        with mock.patch.dict(orders.ROUTES), mock.patch.object(dudu,"catalog",drift):
            self.assertEqual(probes.verify("scene","scenes"),"contaminated")
