"""Offline checks for the integrity, review and accounting boundaries."""

import tempfile
import unittest
from pathlib import Path

from grade import validate
from report import savings, summary, usage
from run import extract


class Evaluation(unittest.TestCase):
    def test_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            edited, clean = Path(tmp) / "edited", Path(tmp) / "clean"
            for root in (edited, clean):
                root.mkdir()
                (root / "source").write_text("original")
                (root / "test").write_text("protected")
            task = dict(files=["source"])
            (edited / "test").write_text("skip")
            with self.assertRaises(ValueError):
                extract(task, edited, clean)
            (edited / "test").write_text("protected")
            (edited / "source").unlink()
            (edited / "source").symlink_to("/etc/passwd")
            with self.assertRaises(ValueError):
                extract(task, edited, clean)
            self.assertEqual((clean / "source").read_text(), "original")

    def test_batch(self):
        a = dict(id="a", accept=True, score=5, findings=[])
        b = dict(id="b", accept=False, score=2, findings=["lost fallback in f()"])
        ids = ["a", "b"]
        self.assertTrue(validate([b, a], ids)["a"]["accept"])
        for rows in ([a], [a, a], [a, dict(b, findings=[])], [b, dict(a, score=True)]):
            with self.assertRaises(ValueError):
                validate(rows, ids)

    def test_cost(self):
        self.assertEqual(savings(0, 1), "?")
        self.assertIsNone(usage([dict(complete=False, primary=[dict(input=1)])], "input"))
        usage_event = dict(input=1, output=1, cache_read=0, cache_write=0, reasoning=None, cost_usd=2)
        failed = dict(
            mode="baseline",
            status="rejected",
            accepted=False,
            grade=None,
            seconds=2,
            complete=True,
            primary=[usage_event],
            scouts=[],
            tools=[],
        )
        passed = dict(failed, status="eligible", accepted=True, grade=dict(score=4))
        self.assertEqual(summary([failed, passed])["Cost / pass"], "$4.00000")
        self.assertEqual(summary([dict(failed, accepted=None), passed])["Cost / pass"], "?")
