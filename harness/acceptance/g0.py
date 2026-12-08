"""Run the G0 repository, architecture artifact, task and baseline checks."""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

from harness.task_board import G0_CHECKS, PHASES, ROOT, graph_text, ledger_text, load_cards

DIRECTORIES = (
    ".agents/skills/efw-orchestrator",
    "harness/preflight", "harness/scripts", "harness/acceptance", "harness/reports",
    "configs", "protocols", "simulation/robot_adapter", "simulation/ros2_ws",
    "simulation/models", "gateway/identity", "gateway/crypto", "gateway/transport",
    "gateway/proxy", "gateway/policy", "gateway/audit", "gateway/hardware",
    "cloud/backend", "cloud/frontend", "deploy", "tests/unit", "tests/integration",
    "tests/security", "tests/performance", "docs/architecture", "docs/development",
    "docs/deployment", "docs/progress",
) + tuple(f"tasks/{phase}" for phase in PHASES)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def run(*args):
    return subprocess.run(args, cwd=ROOT, check=True, text=True, stdout=subprocess.PIPE).stdout


def repository():
    require(Path(run("git", "rev-parse", "--show-toplevel").strip()) == ROOT, "missing root Git repository")
    for directory in DIRECTORIES:
        require((ROOT / directory).is_dir(), f"missing required directory {directory}")
    excluded = (
        ".env", "configs/local/board.json", "credentials/token.txt", "gateway/identity/device.key",
        "gateway/crypto/ca.pem", "harness/reports/local/run/output.txt", "state.sqlite3",
    )
    for path in excluded:
        run("git", "check-ignore", "--no-index", "-q", "--", path)
    tracked = run("git", "ls-files", "-z").split("\x00")
    for path in filter(None, tracked):
        result = subprocess.run(
            ["git", "check-ignore", "--no-index", "-q", "--", path], cwd=ROOT, check=False,
        )
        require(result.returncode == 1, f"tracked ignored file or ignore check failed: {path}")


def architecture():
    for name in ("README.md", "AGENTS.md", "PLANS.md", "PROJECT.md", "docs/architecture/topology.md"):
        require((ROOT / name).stat().st_size > 0, f"missing architecture or guide content in {name}")


def task_mechanism():
    cards = load_cards()
    taskbook = (ROOT / "overall_solution.txt").read_text().split("## 07.", 1)[1].split("## 08.", 1)[0]
    expected = {}
    for task_id, dependency_line in re.findall(
        r"^\*\*([A-Z]{3}-\d{3})｜[^\n]+\*\*\n\n- 依赖：([^\n]+)", taskbook, re.M,
    ):
        expected[task_id] = re.findall(r"[A-Z]{3}-\d{3}", dependency_line)
    require(len(cards) == len(expected) == 40, "expected exactly 40 task cards and taskbook entries")
    require({task_id: card["dependencies"] for task_id, card in cards.items()} == expected,
            "task IDs or dependencies differ from the taskbook")
    require((ROOT / "TASKS.md").read_text() == ledger_text(cards), "run status.sh --write to refresh TASKS.md")
    require((ROOT / "docs/architecture/task-dependencies.mmd").read_text() == graph_text(cards),
            "run status.sh --write to refresh the graph")
    skill = (ROOT / ".agents/skills/efw-orchestrator/SKILL.md").read_text()
    require(skill.startswith("---\nname: efw-orchestrator\ndescription: "), "invalid project Skill metadata")
    for name in ("preflight", "status", "run_task", "test_all", "collect_evidence"):
        script = ROOT / "harness/scripts" / f"{name}.sh"
        require(script.stat().st_mode & 0o111, f"script is not executable: {script.name}")
        run("bash", "-n", str(script))


def baseline():
    path = ROOT / "docs/development/environment-baseline.md"
    require(path.stat().st_size > 0, "missing environment baseline")
    output = run("harness/scripts/preflight.sh")
    require("Distribution:" in output and "Python:" in output, "preflight did not output the local baseline")
    with tempfile.TemporaryDirectory() as ignored_target:
        result = subprocess.run(
            [str(ROOT / "harness/scripts/preflight.sh"), "--rk-host", "localhost", "--rk-port", "0"],
            cwd=ignored_target, capture_output=True, check=False,
        )
        require(result.returncode == 2 and b"range 1" in result.stderr, "preflight did not reject invalid SSH port")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_id", choices=G0_CHECKS, nargs="?")
    args = parser.parse_args()
    failed = False
    for task_id, check in zip(G0_CHECKS, (repository, architecture, task_mechanism, baseline)):
        if args.task_id and task_id != args.task_id:
            continue
        try:
            check()
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            failed = True
            print(f"FAIL {task_id} — {error}")
        else:
            print(f"PASS {task_id} — {check.__name__}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
