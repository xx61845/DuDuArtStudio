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
            root = Path(tmp).resolve()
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
                command=sys.executable, env={"PYTHONPATH": str(Path(dudu.__file__).resolve().parents[1])},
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
                for field, label in (("scene", "장면"), ("view", "구도")):
                    bad = await client.call_tool("brief", dict(request, **{field: "missing"}))
                    self.assertTrue(bad.is_error)
                    self.assertIn(label, bad.content[0].text)
                for tool in ("job", "sources", "library"):
                    self.assertFalse((await client.call_tool(tool, calls[tool])).is_error, tool)
                self.assertTrue((await client.call_tool("job", dict(key=other))).is_error)
                self.assertEqual(files, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})

                declaration = root / workspace.HOME / "project.json"
                save(declaration, dict(read(declaration), project_id="Changed"))
                for tool, args in calls.items():
                    self.assertTrue((await client.call_tool(tool, args)).is_error, tool)
