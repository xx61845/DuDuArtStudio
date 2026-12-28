"""A local marketplace must install without reading or writing the user's Codex home."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest
import zipfile

from artstudio import __version__

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "dudu-artstudio"
SCRIPT = Path("skills/dudu-art-production/scripts/dudu.ps1")


class PluginTest(unittest.TestCase):
    def test_release(self):
        meta = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf8"))
        self.assertEqual(meta["version"], __version__)
        self.assertEqual(tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]["version"], __version__)
        self.assertEqual(meta["name"], PLUGIN.name)
        self.assertTrue((PLUGIN / SCRIPT).is_file())
        skills = list(PLUGIN.glob("skills/*/SKILL.md"))
        self.assertEqual([p.parent.name for p in skills], ["dudu-art-production"])
        wheel = ROOT / f"dist/dudu_artstudio-{__version__}-py3-none-any.whl"
        if wheel.is_file():
            expected = {p.relative_to(ROOT / "src").as_posix() for p in (ROOT / "src/artstudio").rglob("*")
                        if p.is_file() and "__pycache__" not in p.parts}
            with zipfile.ZipFile(wheel) as archive:
                self.assertEqual({n for n in archive.namelist() if n.startswith("artstudio/")}, expected)

    @unittest.skipUnless(shutil.which("codex"), "local Codex CLI required")
    def test_local_install_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "Codex Home"
            home.mkdir()

            def plugin(*args):
                proc = subprocess.run(["codex", "plugin", *args, "--json"],
                                      cwd=tmp, timeout=30, capture_output=True,
                                      env=dict(os.environ, CODEX_HOME=str(home)))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return json.loads(proc.stdout)

            market = plugin("marketplace", "add", str(ROOT))["marketplaceName"]
            key = "dudu-artstudio@" + market
            entry = plugin("add", key)
            self.assertEqual(entry["version"], __version__)
            cached = Path(entry["installedPath"])
            self.assertTrue(cached.resolve().is_relative_to(home.resolve()))
            self.assertEqual((cached / SCRIPT).read_bytes(), (PLUGIN / SCRIPT).read_bytes())
            self.assertTrue(plugin("list", "-m", market)["installed"][0]["enabled"])
            plugin("remove", key)
            self.assertEqual(plugin("list", "-m", market)["installed"], [])
            plugin("marketplace", "remove", market)
