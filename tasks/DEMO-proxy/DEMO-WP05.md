# DEMO-WP05 · 授权测试报告适配

```json
{
  "task_id": "DEMO-WP05",
  "title": "授权测试报告适配",
  "phase": "DEMO",
  "priority": "P0",
  "status": "DONE",
  "dependencies": [
    "DEMO-WP01"
  ],
  "execution_target": "WSL",
  "objective": "校验来源与历史证据引用，独立标注访问路径和轮次，不推断失陷",
  "inputs": [
    "SEC-011",
    "PLANS.md"
  ],
  "implementation_steps": [
    "校验来源与历史证据引用，独立标注访问路径和轮次，不推断失陷"
  ],
  "deliverables": [
    "deployment/test_reporter.py",
    "授权测试报告适配测试证据"
  ],
  "acceptance_criteria": [
    "校验来源与历史证据引用，独立标注访问路径和轮次，不推断失陷"
  ],
  "test_commands": [
    ".venv/bin/python -m pytest -q tests/unit -k demo"
  ],
  "risk_level": "L1",
  "rollback_plan": "结束本次临时进程，保留原服务及历史记录。",
  "evidence": [
    "harness/reports/local/DEMO-WP02-07-unit.LJeaqh7L/output.txt"
  ],
  "result": "本机验收通过：53 passed，69 deselected。",
  "risk": "真实设备状态以验收观测为准"
}
```
