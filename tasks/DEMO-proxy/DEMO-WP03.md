# DEMO-WP03 · OTA 策略管理

```json
{
  "task_id": "DEMO-WP03",
  "title": "OTA 策略管理",
  "phase": "DEMO",
  "priority": "P0",
  "status": "DONE",
  "dependencies": [
    "DEMO-WP01"
  ],
  "execution_target": "WSL、RK3588",
  "objective": "保存发布下发，核实接收和生效版本，失败不冒充成功",
  "inputs": [
    "CLD-003",
    "PLANS.md"
  ],
  "implementation_steps": [
    "保存发布下发，核实接收和生效版本，失败不冒充成功"
  ],
  "deliverables": [
    "cloud/backend/demo_service.py",
    "OTA 策略管理测试证据"
  ],
  "acceptance_criteria": [
    "保存发布下发，核实接收和生效版本，失败不冒充成功"
  ],
  "test_commands": [
    ".venv/bin/python -m pytest -q tests/unit -k demo"
  ],
  "risk_level": "L2",
  "rollback_plan": "结束本次临时进程，保留原服务及历史记录。",
  "evidence": [
    "harness/reports/local/DEMO-WP02-07-unit.LJeaqh7L/output.txt"
  ],
  "result": "本机验收通过：53 passed，69 deselected；真实 RK3588 联调由 DEMO-WP08 验收。",
  "risk": "真实设备状态以验收观测为准"
}
```
