"""Optional browser regression. Install Playwright and its Chromium browser to run."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path("adaptive-sdd/workflow/skills/reporting-observations")


@unittest.skipUnless(sync_playwright, "Playwright is optional")
class DashboardBrowserTests(unittest.TestCase):
    def test_filtering_and_evidence_in_both_editions(self):
        with sync_playwright() as runner, tempfile.TemporaryDirectory() as tmp:
            browser = runner.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"))
            for edition in [ROOT, ROOT / "ko"]:
                skill = edition / SKILL
                with self.subTest(edition=edition):
                    output = Path(tmp) / "dashboard.html"
                    cmd = [sys.executable, "-I", "-B", str(skill / "scripts/observe.py")]
                    snapshot = subprocess.check_output(cmd + ["collect", str(skill / "examples/analysis.json")])
                    output.write_bytes(subprocess.check_output(cmd + ["report", "-", "--format", "html"], input=snapshot))
                    page = browser.new_page()
                    errors = []
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    page.goto(output.as_uri())
                    self.assertEqual(page.locator(".card strong").all_text_contents(), ["12", "3", "4", "4"])
                    self.assertIn("conflict-found × 1 (1/2)", page.locator("main").inner_text())
                    filters = page.locator(".filters select")
                    filters.nth(0).select_option("r1")
                    filters.nth(1).select_option("verify")
                    self.assertEqual(page.locator(".card strong").all_text_contents(), ["4", "2", "2", "2"])
                    page.locator("nav button").nth(2).click()
                    page.locator(".entry summary").last.click()
                    traced = page.locator("details.entry[open] tbody tr").all_text_contents()
                    self.assertEqual([s[:6] for s in traced], ["run-02", "run-03", "run-04"])
                    self.assertFalse(errors)
                    page.close()
            browser.close()
