# DEMO-WP02 · OTA Guard

```json
{
  "task_id": "DEMO-WP02",
  "title": "OTA Guard",
  "phase": "DEMO",
  "priority": "P0",
  "status": "DONE",
  "dependencies": [
    "DEMO-WP01"
  ],
  "execution_target": "RK3588",
  "objective": "独立 TLS 入口、固定接口、默认拒绝、验签预留和健康检查，拒绝请求零转发",
  "inputs": [
    "SEC-007",
    "PLANS.md"
  ],
  "implementation_steps": [
    "独立 TLS 入口、固定接口、默认拒绝、验签预留和健康检查，拒绝请求零转发"
  ],
  "deliverables": [
    "gateway/ota_guard.py",
    "OTA Guard测试证据"
  ],
  "acceptance_criteria": [
    "独立 TLS 入口、固定接口、默认拒绝、验签预留和健康检查，拒绝请求零转发"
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
