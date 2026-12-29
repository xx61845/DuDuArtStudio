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
        history = self.run_cmd("lessons", "--archive")
        self.assertEqual([], history["errors"])
        self.assertEqual(set(ids), {n["id"] for n in history["entries"] if n["journal"] == "matching"})
        with self.assertRaises(ValueError):
            self.record(evidence="extra\n## invalid")
        self.assertEqual(self.journal.read_bytes(), text)

    def test_archive_survives_profile_removal_and_verifies_proposal_links(self):
        key = self.record()
        other = self.record(evidence="second.png")
        candidate = self.propose(key)
        proposal = candidate["proposal_id"]
        knowledge.verify_links(self.root, "Main", key, proposal)
        for profile, source, target in (("Preview", key, None), ("Main", other, proposal),
                                        ("Main", "../bad", None), ("Main", key, "../bad")):
            with self.assertRaises(ValueError):
                knowledge.verify_links(self.root, profile, source, target)
        original = self.journal.read_text(encoding="utf8")
        stamp = orders.digest(orders.profile(self.root, "Main"))
        self.journal.parent.rename(self.root / "OldProfile")
        history = self.run_cmd("lessons", "--archive", "--profile", "Main", "--search", "PRIVATE")
        self.assertFalse(history["errors"])
        note, = history["entries"]
        self.assertEqual((key, "Main", stamp, "missing"),
                         (note["id"], note["profile"], note["profile_sha256"], note["journal"]))
        self.assertIn(note["entry"], original)
        self.assertFalse(self.journal.parent.exists())
        self.assertEqual([], self.run_cmd("lessons", "--archive", "--profile", "Preview")["entries"])
        knowledge.verify_links(self.root, "Main", key, proposal)
        path = Path(candidate["path"])
        save(path, dict(read(path), method="changed"))
        with self.assertRaises(ValueError):
            knowledge.verify_links(self.root, "Main", key, proposal)
        settings = self.root / workspace.HOME / "project.json"
        save(settings, dict(read(settings), project_id="OtherGame"))
        with self.assertRaises(ValueError):
            knowledge.verify_links(self.root, "Main", key)
        self.assertFalse(self.run_cmd("lessons", "--archive")["entries"])

    def test_changed_journal_and_bad_archives_are_diagnosed_without_repair(self):
        key = self.record()
        archive = self.root / "DuDuArtArchive" / "lessons" / (key + ".json")
        original = archive.read_bytes()
        self.journal.write_text(self.journal.read_text(encoding="utf8").replace("오류", "정상"), encoding="utf8")
        self.assertEqual("changed", self.run_cmd("lessons", "--archive")["entries"][0]["journal"])
        with self.assertRaises(ValueError):
            self.propose(key)
        self.assertEqual(original, archive.read_bytes())
        save(archive, dict(read(archive), entry="forged"))
        self.assertEqual("archive_invalid", self.run_cmd("lessons", "--archive")["errors"][0]["reason"])
        with self.assertRaises(ValueError):
            knowledge.verify_links(self.root, "Main", key)
        archive.unlink()
        self.assertEqual("archive_missing", self.run_cmd("lessons", "--archive")["errors"][0]["reason"])
        self.assertFalse(archive.exists())

    def test_legacy_note_is_not_silently_backfilled(self):
        key = "a" * 32
        self.journal.write_text(f"## {key} · technical · 2026-01-01\n\n    기존 기록\n", encoding="utf8")
        result = self.propose(key)
        self.assertEqual([], self.run_cmd("lessons", "--archive")["errors"])
        with self.assertRaises(ValueError):
            knowledge.verify_links(self.root, "Main", key, result["proposal_id"])

    def test_failed_copy_keeps_journal_but_cannot_back_a_proposal(self):
        with patch.object(knowledge, "save", side_effect=OSError("no space")), self.assertRaises(OSError):
            self.record()
        error, = self.run_cmd("lessons", "--archive")["errors"]
        self.assertEqual("archive_missing", error["reason"])
        self.assertIn(error["id"], self.journal.read_text(encoding="utf8"))
        with self.assertRaises(ValueError):
            self.propose(error["id"])
        self.assertFalse((self.root / "Saved").exists())

    def test_linked_archive_is_never_used_as_evidence(self):
        key = self.record()
        archive = self.root / "DuDuArtArchive" / "lessons" / (key + ".json")
        (self.root / "linked.json").hardlink_to(archive)
        with self.assertRaises(ValueError):
            knowledge.verify_links(self.root, "Main", key)
        self.assertFalse(self.run_cmd("lessons", "--archive")["entries"])
        with self.assertRaises(ValueError):
            self.propose(key)

    def test_proposal_is_local_and_does_not_copy_the_journal(self):
        for category in ("hypothesis", "project"):
            with self.assertRaises(ValueError):
                self.propose(self.record(category))
        key = self.record()
        for bad in (dict(method="Sample 장면"), dict(method="private/folder"), dict(method=key), dict(exclude="prop")):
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
