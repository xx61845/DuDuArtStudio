import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from artstudio import knowledge, orders, workspace
from artstudio.project import read, save


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.parser = argparse.ArgumentParser()
        knowledge.commands(self.parser.add_subparsers(dest="cmd"))
        for name in ("Main", "Preview"):
            p = workspace.template(name)
            p.update(draft=False, direction="시인성", rights="가상 시험 자료", must=["판독"], reject=["모호함"],
                     references=[dict(title="예시", url="https://example.org", lesson="시험")])
            workspace.initialize(self.root, "Sample" if name == "Main" else None, name, data=p)
        self.journal = self.root / workspace.HOME / "Main" / "lessons.md"

    def run_cmd(self, *args):
        return knowledge.execute(self.root, self.parser.parse_args(args))

    def record(self, category="technical", evidence="private.png"):
        return self.run_cmd("lesson", "--category", category, "--condition", "상태 전환",
                            "--observation", "오류", "--action", "수정", "--result", "개선",
                            "--exception", "정적", "--author", "검토자", "--evidence", evidence)["id"]

    def propose(self, key, method="보정", exclude="ui"):
        return self.run_cmd("propose", "--lesson", key, "--rule", "static-bake-uv",
                            "--department", "technical", "--kind", "prop", "--exclude", exclude,
                            "--condition", "베이크", "--method", method, "--exception", "제출",
                            "--proof", "전후 결과와 반례 확인")

    def test_two_writers_preserve_manual_text_and_profile_isolation(self):
        self.assertEqual([], self.run_cmd("lessons")["entries"])
        self.assertFalse(self.journal.exists())
        self.journal.write_bytes(b"# Existing\r\n")
        with ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(lambda s: self.record(evidence=s), ("first.png", "second.png")))
        text = self.journal.read_bytes()
        self.assertTrue(text.startswith(b"# Existing\r\n"))
        self.assertTrue(all(text.count(key.encode()) == 1 for key in ids))
        self.assertEqual(1, len(self.run_cmd("lessons", "--search", "FIRST")["entries"]))
        self.assertEqual([], self.run_cmd("lessons", "--profile", "Preview")["entries"])
        with self.assertRaises(ValueError):
            self.record(evidence="extra\n## invalid")
        self.assertEqual(self.journal.read_bytes(), text)

    def test_proposal_is_local_and_does_not_copy_the_journal(self):
        for category in ("hypothesis", "project"):
            with self.assertRaises(ValueError):
                self.propose(self.record(category))
        key = self.record()
        for bad in (dict(method="Sample 장면"), dict(method="private/folder"), dict(exclude="prop")):
            with self.assertRaises(ValueError):
                self.propose(key, **bad)
        self.assertFalse((self.root / "Saved").exists())
        result = self.propose(key)
        path = Path(result["path"])
        self.assertEqual(self.root / "Saved/DuDu/proposals", path.parent)
        proposal = read(path)
        self.assertEqual(proposal["status"], "candidate")
        for private in ("private.png", "Sample", key, "검토자"):
            self.assertNotIn(private, path.read_text(encoding="utf8"))

    def test_active_only_counterexample_and_rule_replacement(self):
        published = orders.brief(self.root, "상자", kind="prop")["rules"]
        original = next(r for r in published if r["id"] == "static-bake-uv")
        self.assertIn(original, knowledge.select("radio", {"technical": {}}))
        self.assertNotIn(original, knowledge.select("ui", {"technical": {}}))
        self.assertNotIn(original, knowledge.select("prop", {"material": {}}))
        draft = self.propose(self.record())["proposal"]
        self.assertEqual(original["version"] + 1, draft["version"])
        with tempfile.TemporaryDirectory() as directory:
            lib = Path(directory)
            save(lib / "departments.json", {"technical": {}})
            with patch.object(knowledge, "LIBRARY", lib):
                rules = lib / "rules.json"
                save(rules, [original, draft])
                self.assertEqual([original], orders.brief(self.root, "상자")["rules"])
                new = dict(draft, status="active")
                save(rules, [original, new])
                with self.assertRaises(ValueError):
                    orders.brief(self.root, "상자")
                save(rules, [dict(original, status="retired"), new])
                self.assertEqual([new], orders.brief(self.root, "상자")["rules"])
                self.assertNotIn(new, orders.brief(self.root, "메뉴", kind="ui")["rules"])
                self.assertEqual("active", original["status"])
                self.assertNotIn(new, published)
