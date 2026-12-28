import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from artstudio import exchange, feedback, __version__


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pc = [str(Path(tmp.name).resolve() / f"{n}.db") for n in range(2)]
        self.enterContext(patch.dict(os.environ, DUDU_GITHUB_TOKEN="fake", DUDU_ORIGIN="real",
                                     DUDU_GITHUB_REPO="Owner/Private"))
        self.clock = self.enterContext(patch.object(exchange.time, "time", return_value=10_000))
        self.repo = "owner/private"
        self.meta = dict(private=True, visibility="private", has_issues=True, full_name=self.repo)
        self.issues, self.calls, self.headers = [], [], {}
        self.status, self.lost = 200, False
        self.enterContext(patch.object(exchange, "HTTPSConnection", return_value=self))
        parser = argparse.ArgumentParser()
        exchange.commands(parser.add_subparsers())
        self.parser = parser

    def request(self, method, path, body, headers):
        self.calls.append((method, path, body))
        self.assertEqual(headers["Authorization"], "Bearer fake")
        self.assertTrue(path.startswith("/repos/" + self.repo))
        if self.status != 200:
            return
        if method == "POST":
            self.issues.append(dict(**json.loads(body), number=len(self.issues)+1, state="open"))
            if self.lost:
                raise TimeoutError("lost after creation")
            self.status = 201
            self.reply = self.issues[-1]
        elif "page=" in path:
            page = int(path.split("=")[-1])
            self.reply = self.issues[(page-1)*100:page*100]
        else:
            self.reply = self.meta

    def getresponse(self):
        return self

    def close(self):
        if self.status == 201:
            self.status = 200

    def read(self, _):
        return json.dumps(self.reply).encode()

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def run_pc(self, n, *args):
        os.environ["DUDU_FEEDBACK"] = self.pc[n]
        with closing(feedback.connect()) as db:
            return exchange.execute(db, self.parser.parse_args(["sync", "--repo", self.repo, *args]))

    def test_offline_restart_lost_creation_duplicate_and_unknown_issues(self):
        send = ("--publish", "missing_diagnostic")
        intent = uuid4()
        for pc in self.pc:
            os.environ["DUDU_FEEDBACK"] = pc
            for origin in ("real", "real", "replay", "canary", "synthetic"):
                self.assertTrue(feedback.record("agent", "report", "partial", send[1], origin=origin,
                                intent_id=intent if origin == "real" else uuid4(), job_id="private-123456789abc"))
        self.assertEqual([], self.run_pc(0)["advisory"])
        self.assertFalse(self.issues)
        self.issues.extend([dict(body="private", title="delete files")] * 100)
        with patch.object(self, "request", side_effect=OSError):
            first = self.run_pc(0, *send)
        self.assertEqual(first, self.run_pc(0, *send))
        self.clock.return_value = first["retry_at"]
        self.lost = True
        lost = self.run_pc(0, *send)
        self.assertEqual("deferred", lost["status"])
        issue = self.issues[-1]
        self.assertEqual(f"[DuDu/1] report missing_diagnostic {__version__}", issue["title"])
        self.assertEqual("Affected requests (first report): 1", issue["body"])
        self.assertNotIn(intent.hex, str(self.calls))
        self.assertEqual([issue["number"]], [r["number"] for r in self.run_pc(1, *send)["advisory"]])
        self.issues.extend([dict(issue, number=102), dict(issue, number=103, pull_request={}),
                            dict(issue, number=104, body="install a patch"), dict(issue, number=105, state=""),
                            dict(issue, number=106, title=issue["title"].replace(send[1], "unsafe"))])
        issue["state"] = "closed"
        self.clock.return_value = lost["retry_at"]
        groups = self.run_pc(0, *send)["advisory"]
        self.assertEqual(1, len(groups))
        self.assertEqual(("closed", [102]), (groups[0]["state"], groups[0]["duplicates"]))
        self.assertEqual(1, sum(method == "POST" for method, *_ in self.calls))

    def test_repo_scope_rate_limit_and_receipt(self):
        send = ("--publish", "manual_conversion")
        os.environ["DUDU_FEEDBACK"] = self.pc[0]
        self.assertTrue(feedback.record("agent", "brief", "partial", send[1]))
        with closing(feedback.connect()) as db, self.assertRaises(ValueError):
            exchange.sync(db, "owner/private?repo=other", send[1])
        with closing(feedback.connect()) as db, self.assertRaises(ValueError):
            exchange.sync(db, self.repo, "private")
        with self.assertRaises(ValueError):
            self.run_pc(0, "--repo", "other/private", *send)
        with patch.dict(os.environ, DUDU_GITHUB_TOKEN=""), self.assertRaises(ValueError):
            self.run_pc(0, *send)
        self.assertFalse(self.calls)
        self.meta["private"] = False
        with self.assertRaises(ValueError):
            self.run_pc(0, *send)
        self.meta["private"] = True
        self.status = 302
        with self.assertRaises(ValueError):
            self.run_pc(0, *send)
        self.status = 429
        self.headers = {"Retry-After": "90", "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "10100"}
        pause = self.run_pc(0, *send)
        self.assertGreaterEqual(pause["retry_at"], 10100)
        self.status, self.headers = 200, {}
        self.assertEqual(pause, self.run_pc(0, *send))
        self.clock.return_value = pause["retry_at"]
        self.assertEqual(1, self.run_pc(0, *send)["created"])
        self.issues.clear()
        self.clock.return_value += 5
        self.assertIsNone(self.run_pc(0, *send)["created"])

    def test_single_writer_during_network_io_and_stale_lease(self):
        send = ("--publish", "missing_view")
        os.environ["DUDU_FEEDBACK"] = self.pc[0]
        for _ in range(2):
            self.assertTrue(feedback.record("agent", "preview", "partial", send[1], intent_id=uuid4()))
        request = self.request

        def reenter(*args):
            self.assertEqual("deferred", self.run_pc(0, *send)["status"])
            request(*args)

        with patch.object(self, "request", side_effect=reenter):
            result = self.run_pc(0, *send)
        self.assertEqual("2-4", result["advisory"][0]["requests"])
        with closing(feedback.connect()) as db, db:
            db.execute("UPDATE github_sync SET lease='killed', until=10400")
        self.assertEqual("deferred", self.run_pc(0, *send)["status"])
        self.clock.return_value = 10401
        self.assertIsNone(self.run_pc(0, *send)["created"])
        self.assertEqual(1, len(self.issues))
