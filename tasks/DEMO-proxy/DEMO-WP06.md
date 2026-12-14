# DEMO-WP06 · 统一安全事件中心

```json
{
  "task_id": "DEMO-WP06",
  "title": "统一安全事件中心",
  "phase": "DEMO",
  "priority": "P0",
  "status": "DONE",
  "dependencies": [
    "DEMO-WP01"
  ],
  "execution_target": "WSL",
  "objective": "三方事件认证、去重、持久化、分轮指标、历史查询和 SSE",
  "inputs": [
    "SEC-011",
    "PLANS.md"
  ],
  "implementation_steps": [
    "三方事件认证、去重、持久化、分轮指标、历史查询和 SSE"
  ],
  "deliverables": [
    "cloud/backend/demo_hub.py",
    "统一安全事件中心测试证据"
  ],
  "acceptance_criteria": [
    "三方事件认证、去重、持久化、分轮指标、历史查询和 SSE"
  ],
  "test_commands": [
    ".venv/bin/python -m pytest -q tests/unit -k demo",
    ".venv/bin/python -m harness.acceptance.dashboard_reports"
  ],
  "risk_level": "L1",
  "rollback_plan": "结束本次临时进程，保留原服务及历史记录。",
  "evidence": [
    "harness/reports/local/DEMO-WP02-07-unit.LJeaqh7L/output.txt",
    "harness/reports/console/README.md",
    "tests/unit/test_demo_reports.py"
  ],
  "result": "两条路径上报与裁决关联、去重、回放隔离、分页与 SSE 通过本机回归。",
  "risk": "真实设备状态以验收观测为准"
}
```
