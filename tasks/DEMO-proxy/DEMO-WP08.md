# DEMO-WP08 · 真狗联调与验收

```json
{
  "task_id": "DEMO-WP08",
  "title": "真狗联调与验收",
  "phase": "DEMO",
  "priority": "P0",
  "status": "WAITING_USER",
  "dependencies": [
    "DEMO-WP01",
    "DEMO-WP02",
    "DEMO-WP03",
    "DEMO-WP04",
    "DEMO-WP05",
    "DEMO-WP06",
    "DEMO-WP07"
  ],
  "execution_target": "三端",
  "objective": "执行 T01–T14，恢复可信状态后进行防护测试，验收后冻结",
  "inputs": [
    "ROB-008",
    "PLANS.md"
  ],
  "implementation_steps": [
    "执行 T01–T14，恢复可信状态后进行防护测试，验收后冻结"
  ],
  "deliverables": [
    "harness/reports/DEMO-acceptance.md",
    "真狗联调与验收测试证据"
  ],
  "acceptance_criteria": [
    "执行 T01–T14，恢复可信状态后进行防护测试，验收后冻结"
  ],
  "test_commands": [
    ".venv/bin/python -m pytest -q tests/unit -k demo"
  ],
  "risk_level": "L3",
  "rollback_plan": "结束本次临时进程，保留原服务及历史记录。",
  "evidence": [
    "harness/reports/DEMO-acceptance.md",
    "harness/reports/local/DEMO-WP02-07-unit.LJeaqh7L/output.txt",
    "harness/reports/local/DEMO-WP08-RK-isolated.S7tRdkmz/output.txt",
    "harness/reports/local/DEMO-WP08-dashboard.WTj0bRqa/output.txt",
    "harness/reports/local/DEMO-WP08-unit.nAM2HcT5/output.txt",
    "harness/reports/demo/demo-proxy.png",
    "harness/reports/demo/demo-policy.png",
    "docs/progress/current.md"
  ],
  "result": "T03–T11 已按验收矩阵通过本机或真实 RK3588 分项测试；真实 RK3588 策略全状态流转、两类拒绝、零转发和重启恢复通过。T01、T02、T12、T13、T14 待 Jetson 有线链路恢复后验收，当前 eth1 为 NO-CARRIER，整体验收未完成。",
  "risk": "真实设备状态以验收观测为准",
  "batch_two_approval": "docs/progress/current.md",
  "hardware_acceptance_deferred": true
}
```
