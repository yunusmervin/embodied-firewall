"""Validate Markdown task cards, render the task ledger, and dispatch G0 checks."""

import argparse
import graphlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASES = ("P0-project", "P1-environment", "P2-hil", "P3-security", "P4-cloud", "P5-delivery", "P6-go2-onboard", "DEMO-proxy", "ENC-data", "GEO-fence")
STATES = ("TODO", "READY", "RUNNING", "TESTING", "DONE", "BLOCKED", "WAITING_USER")
LIST_FIELDS = (
    "dependencies", "inputs", "implementation_steps", "deliverables",
    "acceptance_criteria", "test_commands", "evidence",
)
TEXT_FIELDS = (
    "task_id", "title", "phase", "priority", "status", "execution_target",
    "objective", "risk_level", "rollback_plan",
)
G0_CHECKS = ("PRJ-001", "PRJ-002", "PRJ-003", "PRJ-004")
LOCAL_CHECKS = {
    "ENV-001": ("harness/acceptance/check_toolchain.sh",),
    "ENV-004": ("harness/acceptance/check_simulation.sh", "ros"),
    "ENV-005": ("harness/acceptance/check_simulation.sh", "gazebo"),
    "ENV-006": ("harness/acceptance/check_simulation.sh", "model"),
    "ENV-007": ("harness/acceptance/check_simulation.sh", "controls"),
    "HIL-001": (".venv/bin/python", "-m", "pytest", "-q", "tests/unit/test_protocol.py"),
    "HIL-002": (".venv/bin/python", "-m", "pytest", "-q", "tests/integration/test_robot_adapter.py"),
    "HIL-004": (".venv/bin/python", "-m", "pytest", "-q", "tests/integration/test_cloud_transport.py"),
}


def load_cards(root=ROOT):
    cards = {}
    for phase in PHASES:
        for path in sorted((root / "tasks" / phase).glob("*.md")):
            blocks = re.findall(r"^```json\n(.*?)^```$", path.read_text(), re.M | re.S)
            if len(blocks) != 1:
                raise ValueError(f"{path.name}: expected one JSON metadata block")
            card = json.loads(blocks[0])
            if not isinstance(card, dict):
                raise ValueError(f"{path.name}: metadata must be a JSON object")
            for field in TEXT_FIELDS:
                if not isinstance(card.get(field), str) or not card[field].strip():
                    raise ValueError(f"{path.name}: missing or invalid {field}")
            for field in LIST_FIELDS:
                values = card.get(field)
                if not isinstance(values, list) or any(not isinstance(value, str) or not value.strip() for value in values):
                    raise ValueError(f"{path.name}: invalid {field}")
                if not values and field not in ("dependencies", "evidence"):
                    raise ValueError(f"{path.name}: empty {field}")
            task_id = card["task_id"]
            if task_id != path.stem or task_id in cards or not re.fullmatch(r"(?:[A-Z]{3}-\d{3}|DEMO-WP0[1-8])", task_id):
                raise ValueError(f"{path.name}: invalid or duplicate task ID")
            if card["phase"] != phase.split("-")[0] or card["status"] not in STATES:
                raise ValueError(f"{task_id}: invalid phase or status")
            if card["risk_level"] not in ("L0", "L1", "L2", "L3"):
                raise ValueError(f"{task_id}: invalid risk level")
            if len(set(card["dependencies"])) != len(card["dependencies"]):
                raise ValueError(f"{task_id}: duplicate dependency")
            card["path"] = path.relative_to(root)
            cards[task_id] = card

    for task_id, card in cards.items():
        missing = set(card["dependencies"]) - cards.keys()
        if missing:
            raise ValueError(f"{task_id}: unknown dependencies {sorted(missing)}")
    graph = graphlib.TopologicalSorter({task_id: card["dependencies"] for task_id, card in cards.items()})
    tuple(graph.static_order())

    for task_id, card in cards.items():
        state = card["status"]
        deps_done = all(cards[dependency]["status"] == "DONE" for dependency in card["dependencies"])
        if card["phase"] in ("ENC", "GEO"):
            gate = cards.get("DEMO-WP08", {})
            approval = gate.get("batch_two_approval")
            approved = bool(approval) and approval in gate.get("evidence", [])
            gate_open = gate.get("status") == "DONE" or gate.get("hardware_acceptance_deferred") is True
            deps_done = deps_done and gate_open and approved
        if not deps_done and state in ("READY", "RUNNING", "TESTING", "DONE"):
            raise ValueError(f"{task_id}: dependencies are not DONE")
        if state == "TODO" and deps_done:
            card["status"] = "READY"
        if state == "DONE" and not card["evidence"]:
            raise ValueError(f"{task_id}: DONE requires recorded evidence")
        for evidence in card["evidence"]:
            path = root / evidence
            if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
                raise ValueError(f"{task_id}: missing or invalid evidence {evidence}")
    return cards


def graph_text(cards):
    lines = ["flowchart TD"]
    for task_id, card in cards.items():
        node = task_id.replace("-", "_")
        lines.append(f'  {node}["{task_id} · {card["title"]}"]')
    for task_id, card in cards.items():
        for dependency in card["dependencies"]:
            lines.append(f'  {dependency.replace("-", "_")} --> {task_id.replace("-", "_")}')
    if "DEMO-WP08" in cards:
        lines += ['  DEMO_WP08 --> Approval["人工确认开发·真狗联调可后置"]',
                  '  Approval --> ENC_001', '  Approval --> GEO_001']
    return "\n".join(lines) + "\n"


def ledger_text(cards):
    counts = {state: sum(card["status"] == state for card in cards.values()) for state in STATES}
    current = next((card["phase"] for card in cards.values() if card["status"] != "DONE"), None)
    lines = [
        "# 任务状态账本",
        "",
        "由任务卡生成。依赖全部完成时，TODO 卡转为 READY。ENC、GEO 需记录人工确认；真狗联调可按批准后置。",
        "阶段验收门以 [PLANS.md](PLANS.md) 为准。",
        "",
        (f"当前未完成任务所属阶段为 {current}。" if current else "当前范围内所有任务已完成。")
        + f"完成 {counts['DONE']}/{len(cards)}，剩余 {len(cards) - counts['DONE']}。",
        "",
        " · ".join(f"{state} {counts[state]}" for state in STATES),
        "",
        "[阶段进度、测试、硬件与审批记录](docs/progress/current.md) · [完整依赖图](docs/architecture/task-dependencies.mmd)",
        "",
        "| 任务 | 阶段 | 状态 | 依赖 |",
        "| --- | --- | --- | --- |",
    ]
    for task_id, card in cards.items():
        dependencies = ", ".join(card["dependencies"]) or "—"
        lines.append(f'| [{task_id} {card["title"]}]({card["path"].as_posix()}) | {card["phase"]} | {card["status"]} | {dependencies} |')
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    status_parser = actions.add_parser("status", help="display the task ledger")
    display = status_parser.add_mutually_exclusive_group()
    display.add_argument("--write", action="store_true", help="refresh the ledger and Mermaid graph")
    display.add_argument("--graph", action="store_true", help="print the Mermaid dependency graph")
    task_parser = actions.add_parser("run-task", help="show a plan or run a registered local check")
    task_parser.add_argument("--plan", action="store_true", help="display the task metadata")
    task_parser.add_argument("task_id")
    args = parser.parse_args()

    try:
        cards = load_cards()
    except (OSError, ValueError) as error:
        print(f"Task board error: {error}", file=sys.stderr)
        return 1

    if args.action == "status":
        if args.write:
            (ROOT / "TASKS.md").write_text(ledger_text(cards))
            (ROOT / "docs/architecture/task-dependencies.mmd").write_text(graph_text(cards))
            print("Updated TASKS.md and docs/architecture/task-dependencies.mmd")
        else:
            print(graph_text(cards) if args.graph else ledger_text(cards), end="")
        return 0

    card = cards.get(args.task_id)
    if card is None:
        task_parser.error(f"unknown task: {args.task_id}")
    if args.plan:
        print((ROOT / card["path"]).read_text(), end="")
        print(f"Effective task state: {card['status']}")
        return 0
    if card["status"] in ("TODO", "BLOCKED", "WAITING_USER"):
        print(f"{args.task_id}: cannot dispatch from {card['status']}. Use --plan to read the card.", file=sys.stderr)
        return 3
    if args.task_id in G0_CHECKS:
        command = (sys.executable, "-m", "harness.acceptance.g0", args.task_id)
    elif args.task_id in LOCAL_CHECKS:
        command = LOCAL_CHECKS[args.task_id]
    else:
        print(f"{args.task_id}: no automated dispatch. Use --plan to read the card.", file=sys.stderr)
        return 4
    return subprocess.run(command, cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
