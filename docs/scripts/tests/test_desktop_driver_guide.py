"""Assert the desktop-control guides match the driver implementation."""

from pathlib import Path
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
PAGE = (
    ROOT
    / "docs/content/docs/cua-sdk/guides/desktop.mdx"
)
DRIVER = ROOT / "libs/python/cua-sandbox/cua_sandbox/interfaces/driver.py"
OPERATE_PAGE = ROOT / "docs/content/docs/cua-driver/guides/operate.mdx"
FENCE = re.compile(r"```bash[^\n]*\n(.*?)```", re.S)


def _launch_agent_block() -> str:
    for match in FENCE.finditer(OPERATE_PAGE.read_text()):
        block = match.group(1)
        if "com.trycua.cua-driver.plist" in block and "<<'PLIST'" in block:
            return block
    raise AssertionError("operate guide LaunchAgent block not found")


class DesktopDriverGuideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = PAGE.read_text()

    def test_driver_connect_matches_the_sdk(self):
        source = DRIVER.read_text()
        self.assertIn("sb.driver.connect()", self.page)
        self.assertRegex(source, r"async def connect\(\s*self,\s*\*,\s*service")
        self.assertIn('service="mcp", transport="mcp"', self.page)

    def test_spacesd_is_the_guest_daemon(self):
        self.assertIn("3211", self.page)
        self.assertIn("SpacesdNotAvailable", self.page)
        self.assertNotRegex(self.page, r"computer-server|:8000|\bport `8000`")
        self.assertNotIn("—", self.page)


class OperateGuideLaunchAgentTests(unittest.TestCase):
    def test_macos_launch_agent_is_interactive(self):
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run(
                ["/bin/bash", "-c", _launch_agent_block()],
                env={**os.environ, "HOME": home},
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            plist_path = Path(home) / "Library/LaunchAgents/com.trycua.cua-driver.plist"
            if shutil.which("plutil"):
                lint = subprocess.run(
                    ["plutil", "-lint", str(plist_path)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(lint.returncode, 0, lint.stderr)
            plist = plistlib.loads(plist_path.read_bytes())

        self.assertEqual(plist["Label"], "com.trycua.cua-driver")
        self.assertEqual(plist.get("ProcessType"), "Interactive")
        self.assertEqual(
            plist["ProgramArguments"],
            [
                "/Applications/CuaDriver.app/Contents/MacOS/cua-driver",
                "serve",
                "--no-automation-prompts",
            ],
        )
        self.assertEqual(plist["LimitLoadToSessionType"], "Aqua")
        self.assertTrue(plist["RunAtLoad"])
        self.assertTrue(plist["KeepAlive"])


if __name__ == "__main__":
    unittest.main()
