import json
import tempfile
import unittest
from pathlib import Path

from harness.task_board import load_cards


class TaskBoardTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.folder = self.root / "tasks/P0-project"
        self.folder.mkdir(parents=True)

    def write_card(self, number, *, status="TODO", dependencies=(), evidence=()):
        task_id = f"PRJ-{number:03}"
        card = {
            "task_id": task_id, "title": f"Task {number}", "phase": "P0", "priority": "P0",
            "status": status, "dependencies": list(dependencies), "execution_target": "local",
            "objective": "Create an artifact", "inputs": ["taskbook"], "implementation_steps": ["write"],
            "deliverables": ["artifact.txt"], "acceptance_criteria": ["read the artifact"],
            "test_commands": ["test -s artifact.txt"], "risk_level": "L1",
            "rollback_plan": "revert the artifact", "evidence": list(evidence),
        }
        (self.folder / f"{task_id}.md").write_text(f"```json\n{json.dumps(card)}\n```\n")

    def test_completed_dependency_unlocks_todo(self):
        (self.root / "artifact.txt").write_text("validated\n")
        self.write_card(1, status="DONE", evidence=("artifact.txt",))
        self.write_card(2, dependencies=("PRJ-001",))
        self.assertEqual(load_cards(self.root)["PRJ-002"]["status"], "READY")

    def test_ready_requires_completed_dependency(self):
        self.write_card(1)
        self.write_card(2, status="READY", dependencies=("PRJ-001",))
        with self.assertRaisesRegex(ValueError, "dependencies are not DONE"):
            load_cards(self.root)

    def test_cycle_is_rejected(self):
        self.write_card(1, dependencies=("PRJ-002",))
        self.write_card(2, dependencies=("PRJ-001",))
        with self.assertRaisesRegex(ValueError, "cycle"):
            load_cards(self.root)

    def test_unknown_dependency_is_rejected(self):
        self.write_card(1, dependencies=("PRJ-002",))
        with self.assertRaisesRegex(ValueError, "unknown dependencies"):
            load_cards(self.root)

    def test_done_requires_evidence(self):
        self.write_card(1, status="DONE")
        with self.assertRaisesRegex(ValueError, "DONE requires recorded evidence"):
            load_cards(self.root)
