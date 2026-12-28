"""Small synthetic experiment for the offline pipeline."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from run import parse, save
from report import savings, usage


class Evaluation(unittest.TestCase):
    def test_final_only(self):
        stream = [
            {"type": "message_end", "message": {"role": "assistant", "stopReason": "toolUse"}},
            {"type": "tool_execution_start", "toolName": "scout"},
            {"type": "message_end", "message": {"role": "toolResult"}},
            {"type": "message_end", "message": {"role": "assistant", "stopReason": "stop"}},
        ]
        last, tools, count = parse((json.dumps(e) + "\n").encode() for e in stream)
        self.assertEqual((last["stopReason"], tools, count), ("stop", ["scout"], 2))

    def test_unknown(self):
        self.assertEqual(savings(0, 1), "?")
        self.assertEqual(savings(1, None), "?")
        self.assertIsNone(usage([dict(complete=False, primary=[dict(input=5)])], "input"))
        self.assertIsNone(usage([dict(complete=True, primary=[dict(input=None)])], "input"))

    def test_grade_resume_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save(root / "manifest.json", dict(tasks=[dict(id="A", prompt="Fixture", checks=["fact"])]))

            def command(name, answers=""):
                script = Path(__file__).with_name(name + ".py")
                return subprocess.check_output([sys.executable, script, root], input=answers, text=True)

            for mode, price in [("baseline", 2), ("hybrid", 1)]:
                folder = root / "A" / mode
                folder.mkdir(parents=True)
                save(folder / "run.json", dict(mode=mode, task="A", run_id=mode, requests=1,
                     seconds=3, modified=False, delegated=False, tools=[], status="completed"))
                (folder / "answer.md").write_text("Candidate")
                events = [dict(event="usage", role="primary", input=1, output=2, cache_read=3,
                               cache_write=0, reasoning=None, cost_usd=price), dict(event="run")]
                (folder / "metrics.jsonl").write_text("\n".join(json.dumps(dict(run_id=mode, **e)) for e in events))
                answer = command("grade", "1\nn\n\n" if mode == "baseline" else "1\ny\n\n")
                self.assertNotIn(mode, answer)
            self.assertEqual(command("grade"), "")
            output = command("report")
            self.assertIn("Passed | 1 | 0", output)
            self.assertIn("A | 50.0% | +0.0s | Worse", output)
            self.assertIn("Cost / pass | $2.00000 | ?", output)
