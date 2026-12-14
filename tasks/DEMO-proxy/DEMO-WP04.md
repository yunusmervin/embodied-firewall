# DEMO-WP04 · 本体安全监测

```json
{
  "task_id": "DEMO-WP04",
  "title": "本体安全监测",
  "phase": "DEMO",
  "priority": "P0",
  "status": "DONE",
  "dependencies": [
    "DEMO-WP01"
  ],
  "execution_target": "Jetson",
  "objective": "只读采集监听、日志、资源、行为，独立身份和心跳重连，标注低信任",
  "inputs": [
    "ROB-006",
    "PLANS.md"
  ],
  "implementation_steps": [
    "只读采集监听、日志、资源、行为，独立身份和心跳重连，标注低信任"
  ],
  "deliverables": [
    "robot/security_monitor.py",
    "本体安全监测测试证据"
  ],
  "acceptance_criteria": [
    "只读采集监听、日志、资源、行为，独立身份和心跳重连，标注低信任"
  ],
  "test_commands": [
    ".venv/bin/python -m pytest -q tests/unit -k demo"
  ],
  "risk_level": "L2",
  "rollback_plan": "结束本次临时进程，保留原服务及历史记录。",
  "evidence": [
    "harness/reports/local/DEMO-WP02-07-unit.LJeaqh7L/output.txt"
  ],
  "result": "本机验收通过：53 passed，69 deselected；真实 Jetson 联调由 DEMO-WP08 验收。",
  "risk": "真实设备状态以验收观测为准"
}
```
