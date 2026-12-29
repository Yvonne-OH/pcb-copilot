"""Adversarial release checks using only local, generated fixtures."""
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from scripts.gerber_continuity_summary import evaluate
from server import __version__
from server.project_scanner import _build_scene_3d
from server.studio import interpret
from server.workflow_runner import verify_manifests

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples/demo-sensor-board"


class ReviewTests(unittest.TestCase):
    def test_spacing_and_pad_evidence(self):
        audit = json.loads((SAMPLE / "verification/cam_audit.json").read_text())
        self.assertTrue(evaluate(audit)["overall_pass"])
        self.assertEqual(audit["threshold_mm"], 0.16)
        layer = audit["inter_island_spacing"]["GTL"]
        saved = layer["min_spacing_mm"]
        for gap in (0.14, None, True, float("nan"), float("inf")):
            with self.subTest(gap=gap):
                layer["min_spacing_mm"] = gap
                self.assertFalse(evaluate(audit)["overall_pass"])
        layer["min_spacing_mm"] = saved
        audit["top_test_pads"][0]["passed"] = "false"
        self.assertFalse(evaluate(audit)["overall_pass"])

    def test_no_invented_board(self):
        with TemporaryDirectory() as tmp:
            outline = Path(tmp) / "empty.GKO"
            outline.touch()
            scene = _build_scene_3d(None, None, outline, [])
            self.assertEqual(scene["boxes"], [])
            self.assertTrue(scene["warnings"])

    def test_all_manifests(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "data").write_bytes(b"test")
            a, b = root / "first", root / "second"
            line = hashlib.sha256(b"test").hexdigest() + "  data\n"
            a.write_text(line)
            b.write_text(line + line + "invalid\n")
            self.assertEqual(verify_manifests(root, [a]), (1, 0))
            self.assertEqual(verify_manifests(root, [a, b]), (4, 2))
            b.write_text("")
            self.assertEqual(verify_manifests(root, [a, b]), (2, 1))
            self.assertEqual(verify_manifests(SAMPLE, [SAMPLE / "production/SHA256SUMS"]),
                             (len((SAMPLE / "production/SHA256SUMS").read_text().splitlines()), 0))

    def test_display_category(self):
        self.assertEqual(interpret("OLED 屏幕板")["category_id"], "hmi_board")
        self.assertEqual(interpret("LED 灯板")["category_id"], "led_driver")

    def test_release_inputs(self):
        manifest = json.loads((ROOT / "package.json").read_text())
        lock = json.loads((ROOT / "package-lock.json").read_text())["packages"]
        self.assertIs(manifest.pop("private"), True)
        self.assertEqual(manifest, lock[""])
        self.assertNotIn("scripts", manifest)
        self.assertEqual(set(lock), {"", "node_modules/playwright-core"})
        dep = lock["node_modules/playwright-core"]
        version = manifest["devDependencies"]["playwright-core"]
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertEqual(dep["version"], version)
        self.assertEqual(dep["resolved"], f"https://registry.npmjs.org/playwright-core/-/playwright-core-{version}.tgz")
        self.assertTrue(dep["integrity"].startswith("sha512-"))
        self.assertFalse(dep.get("hasInstallScript"))
        workflow = (ROOT / ".github/workflows/ci.yml").read_text()
        actions = re.findall(r"uses:\s*(\S+)", workflow)
        self.assertGreaterEqual(len(actions), 3)
        for action in actions:
            self.assertRegex(action, r"^actions/[a-z-]+@[0-9a-f]{40}$")
        self.assertIn("v" + __version__, (ROOT / "web/index.html").read_text())
        self.assertEqual((ROOT / "README.md").read_text().splitlines()[0], "# PCB Copilot " + __version__)
