# DEMO-WP07 · 攻防大屏及 OTA 管理

```json
{
  "task_id": "DEMO-WP07",
  "title": "攻防大屏及 OTA 管理",
  "phase": "DEMO",
  "priority": "P0",
  "status": "DONE",
  "dependencies": [
    "DEMO-WP01"
  ],
  "execution_target": "WSL",
  "objective": "展示三种真实路径、旁路、证据信任、空样本和版本回执，保留控制页",
  "inputs": [
    "ROB-004",
    "PLANS.md"
  ],
  "implementation_steps": [
    "展示三种真实路径、旁路、证据信任、空样本和版本回执，保留控制页"
  ],
  "deliverables": [
    "cloud/frontend/assets/ota-panel.js",
    "攻防大屏及 OTA 管理测试证据",
    "cloud/frontend/assets/operations.js"
  ],
  "acceptance_criteria": [
    "展示三种真实路径、旁路、证据信任、空样本和版本回执，保留控制页"
  ],
  "test_commands": [
    ".venv/bin/python -m pytest -q tests/unit -k demo",
    ".venv/bin/python -m harness.acceptance.dashboard_operations",
    ".venv/bin/python -m harness.acceptance.dashboard_selection",
    ".venv/bin/python -m harness.acceptance.dashboard_security",
    ".venv/bin/python -m harness.acceptance.dashboard_ota",
    ".venv/bin/python -m harness.acceptance.dashboard_reports"
  ],
  "risk_level": "L1",
  "rollback_plan": "结束本次临时进程，保留原服务及历史记录。",
  "evidence": [
    "harness/reports/console/README.md",
    "harness/reports/local/DEMO-WP02-07-unit.LJeaqh7L/output.txt",
    "tests/unit/test_demo_reports.py"
  ],
  "result": "本机 233 项单测及五组浏览器回归通过。两条路径已验证独立显示，外部上报不计作防火墙裁决。真机现场联调归入 DEMO-WP08。",
  "risk": "真实设备状态以验收观测为准"
}
```
