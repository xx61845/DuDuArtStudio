"""Exercise the installed stdio protocol against disposable game data."""
from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from artstudio import dudu, jobs, orders, workspace
from artstudio.project import read, save, sha


@unittest.skipUnless(find_spec("mcp"), "install the mcp extra to test stdio")
class ScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_pinned_profile_and_read_only_scene(self):
        from mcp import Client
        from mcp.client.stdio import StdioServerParameters

        with TemporaryDirectory(prefix="studio scope ") as tmp:
            root = Path(tmp).resolve()/"game"
            root.mkdir()
            ref = root / "view.txt"
            ref.write_text("side")
            for name in ("Preview", "Main"):
                profile = workspace.template(name)
                profile.update(draft=False, direction=name, rights="test", must=["keep"], reject=["omit"])
                profile["scenes"]["01"] = dict(profile["scenes"]["default"], subject=name, setup="light",
                                               views={"side":"left"}, ref=ref.name)
                workspace.initialize(root, "Sample" if name == "Preview" else None, name, data=profile)

            def plan(name):
                return jobs.plan(root, orders.brief(root, "prop", module=name))["id"]

            main, other = plan("Main"), plan("Preview")
            params = StdioServerParameters(
                command=sys.executable, env={"PYTHONPATH": str(Path(dudu.__file__).resolve().parents[1]),
                                             "DUDU_FEEDBACK":str(root.parent/"mcp.sqlite3"),"DUDU_ORIGIN":"synthetic"},
                args=["-B", "-c", "from artstudio.dudu import serve; serve()", "--workspace", str(root),
                      "--profile", "Main"])
            request = dict(asset="prop", kind="prop", scene="01", view="side")
            calls = dict(brief=request, job=dict(key=main), sources=dict(term="UV"), library={})
            files = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            async with Client(params) as client:
                self.assertEqual({t.name for t in (await client.list_tools()).tools}, set(calls))
                result = await client.call_tool("brief", request)
                self.assertFalse(result.is_error, result.content)
                brief = result.structured_content
                self.assertEqual((brief["project_id"], brief["module"], brief["direction"]),
                                 ("Sample", "Main", "Main"))
                self.assertEqual((brief["subject"], brief["setup"]), ("Main", "light · left"))
                self.assertEqual(brief["inputs"], {ref.name: sha(ref)})
                self.assertFalse(brief["allow_import"])
                amended = await client.call_tool("brief", dict(asset="prop",kind="prop",parent=main,
                                                  requirements={"checks":["verify fit"]}))
                self.assertFalse(amended.is_error,amended.content)
                self.assertEqual(amended.structured_content["parent"],main)
                self.assertIn("brief_sha256",amended.structured_content)
                self.assertTrue((await client.call_tool("brief",dict(request,parent=other))).is_error)
                for field, label in (("scene", "장면"), ("view", "구도")):
                    bad = await client.call_tool("brief", dict(request, **{field: "missing"}))
                    self.assertTrue(bad.is_error)
                    self.assertIn(label, bad.content[0].text)
                for tool in ("job", "sources", "library"):
                    self.assertFalse((await client.call_tool(tool, calls[tool])).is_error, tool)
                self.assertTrue((await client.call_tool("job", dict(key=other))).is_error)
                self.assertEqual(files, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})
                profile = root/workspace.HOME/"Main/profile.json"
                save(profile,dict(read(profile),draft=True))
                self.assertTrue((await client.call_tool("brief", request)).is_error)
                preview = (await client.call_tool("brief", dict(request,preview=True))).structured_content
                self.assertTrue(preview["draft"])
                self.assertNotIn("brief_sha256",preview)

                declaration = root / workspace.HOME / "project.json"
                save(declaration, dict(read(declaration), project_id="Changed"))
                for tool, args in calls.items():
                    self.assertTrue((await client.call_tool(tool, args)).is_error, tool)
            from contextlib import closing
            import sqlite3
            with closing(sqlite3.connect(root.parent/"mcp.sqlite3")) as db:
                reasons = dict(db.execute("SELECT reason,count(*) FROM events WHERE surface='mcp' GROUP BY reason"))
                self.assertEqual((reasons["view"],reasons["scene"],reasons["draft"]),(1,1,1))
