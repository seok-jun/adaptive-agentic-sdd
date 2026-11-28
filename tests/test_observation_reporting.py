"""Run the public observation CLI with synthetic evidence in both editions."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path("adaptive-sdd/workflow/skills/reporting-observations")
ATTEMPT = dict(id="run-a", task="item-a", source="ref-a", revision="rev-a",
               scope="synthetic", stage="verify", result="failed", elapsed_ms=0,
               findings=[dict(problem="gap", origin="plan", basis="ref-plan")])


class ObservationReports(unittest.TestCase):
    def invoke(self, edition, *args, rows=None):
        return subprocess.run([sys.executable, "-I", "-B", str(edition / SKILL / "scripts/observe.py"), *args],
                              input=json.dumps(rows).encode(), capture_output=True, check=False)

    def test_freeze_and_render_in_both_editions(self):
        rows = [ATTEMPT, ATTEMPT, dict(ATTEMPT, id="run-b", stage="audit", result="passed",
                                      findings=[dict(problem="gap", origin="build", basis="ref-build")]),
                dict(ATTEMPT, id="run-c", scope="ordinary", elapsed_ms=100)]
        for edition in (ROOT, ROOT / "ko"):
            with self.subTest(edition=edition), tempfile.TemporaryDirectory() as tmp:
                snap = Path(tmp) / "frozen.json"
                collect = self.invoke(edition, "collect", "-", "--output", str(snap), rows=rows)
                self.assertEqual(collect.returncode, 0, collect.stderr)
                self.assertEqual(len(json.loads(snap.read_bytes())), 3)
                digest = hashlib.sha256(snap.read_bytes()).hexdigest()
                for fmt in ("markdown", "html"):
                    out = Path(tmp) / fmt
                    result = self.invoke(edition, "report", str(snap), "--format", fmt, "--output", str(out))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    body = out.read_text(encoding="utf-8")
                    self.assertIn(digest, body)
                    self.assertIn("0 (1/1)", body)
                    self.assertIn("— (0/1)", body)
                    self.assertIn("build (ref-build), plan (ref-plan)", body)
                    if fmt == "html":
                        self.assertIn('<html lang="ko">' if edition.name == "ko" else '<html lang="en">', body)
                    else:
                        self.assertIn("| ordinary | rev-a | verify | 1 |", body)
                        self.assertIn("| synthetic | rev-a | verify | 1 |", body)

    def test_invalid_inputs_and_file_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "snapshot.json"
            for rows in ([ATTEMPT, dict(ATTEMPT, result="passed")], [dict(ATTEMPT, elapsed_ms=True)],
                         [dict(ATTEMPT, findings=[dict(problem="gap", origin="plan")])],
                         [dict(ATTEMPT, raw="unexpected")]):
                self.assertNotEqual(self.invoke(ROOT, "collect", "-", "--output", str(out), rows=rows).returncode, 0)
                self.assertFalse(out.exists())
            out.write_bytes(b"original")
            self.assertNotEqual(self.invoke(ROOT, "collect", "-", "--output", str(out), rows=[]).returncode, 0)
            self.assertEqual(out.read_bytes(), b"original")

    def test_predecessors_and_resolutions(self):
        retry = dict(ATTEMPT, id="run-b", retry_of="run-a", retry_reason="gap",
                     resolves=[{"attempt": "run-a", "problem": "gap"}])
        def collect(rows):
            return self.invoke(ROOT, "collect", "-", rows=rows)
        self.assertEqual(collect([retry, ATTEMPT]).returncode, 0)
        self.assertEqual(collect([retry]).returncode, 0)  # partial export
        for rows in ([retry, dict(ATTEMPT, rework_of="run-b")],
                     [dict(retry, task="item-b"), ATTEMPT],
                     [dict(retry, resolves=[{"attempt": "run-a", "problem": "other"}]), ATTEMPT],
                     [dict(ATTEMPT, cost_microusd=-1)]):
            self.assertNotEqual(collect(rows).returncode, 0)
